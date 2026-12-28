import pytest

from bom_ledger.image_sources import Unavailable
from bom_ledger.image_sync import sync_images

LCSC, TAOBAO, TMALL = 7, 8, 9


class FakeInvenTree:
    """只实现补图用到的接口；上传后零件就有图。"""

    def __init__(self):
        self.rows = {path: [] for path in ("part/", "company/part/", "order/po/", "order/po-line/")}
        self.rows["company/"] = [
            {"pk": LCSC, "name": "立创商城"},
            {"pk": TAOBAO, "name": "淘宝"},
            {"pk": TMALL, "name": "天猫"},
        ]
        self.uploads = []

    def part(self, ipn, image=None, **skus):
        """skus：供应商（lcsc、taobao、tmall）到 SKU 列表；返回零件。"""
        part = {"pk": len(self.rows["part/"]) + 1, "IPN": ipn, "image": image}
        self.rows["part/"].append(part)
        for name, values in skus.items():
            for sku in values:
                supplier = {"lcsc": LCSC, "taobao": TAOBAO, "tmall": TMALL}[name]
                rows = self.rows["company/part/"]
                rows.append({"pk": 100 + len(rows), "part": part["pk"], "supplier": supplier, "SKU": sku})
        return part

    def buy(self, sku, date, time="12:00:00"):
        order = {"pk": 500 + len(self.rows["order/po/"]), "start_date": date, "description": f"{date} {time}"}
        self.rows["order/po/"].append(order)
        supplier_part = next(sp["pk"] for sp in self.rows["company/part/"] if sp["SKU"] == sku)
        self.rows["order/po-line/"].append({"order": order["pk"], "part": supplier_part})

    def list(self, path, **params):
        return [dict(row) for row in self.rows[path]]

    def get(self, path):
        return dict(self._part(path))

    def upload(self, path, field, name, content):
        self._part(path)[field] = f"/media/{name}"
        self.uploads.append((self._part(path)["IPN"], name, content))

    def _part(self, path):
        return next(row for row in self.rows["part/"] if path == f"part/{row['pk']}/")


class Pictures:
    """替身来源：编号到文件名；值为 Unavailable 时表示没取到，没有时表示没有图。"""

    def __init__(self, folder, **found):
        self.folder, self.found, self.asked = folder, found, []

    def __call__(self, key):
        self.asked.append(key)
        name = self.found.get(key)
        if name is Unavailable:
            raise Unavailable(key)
        if name is None:
            return None
        path = self.folder / name
        path.write_bytes(key.encode())
        return path


@pytest.fixture
def client():
    return FakeInvenTree()


def test_parts_without_a_picture_get_one_and_the_rest_are_left_alone(client, tmp_path):
    client.part("C1", lcsc=["C1"])
    client.part("C2", image="/media/mine.jpg", lcsc=["C2"])
    client.part("TB-11-SKU-5", tmall=["11/红"])
    client.part("自制")
    lcsc = Pictures(tmp_path, C1="C1_szlcsc.jpg", C2="C2_szlcsc.jpg")
    taobao = Pictures(tmp_path, **{"11/红": "0003.webp"})
    r = sync_images(client, lcsc, taobao)
    assert client.uploads == [
        ("C1", "C1_szlcsc.jpg", b"C1"),
        ("TB-11-SKU-5", "TB-11-SKU-5_taobao.webp", "11/红".encode()),
    ]
    assert (r.uploaded, r.missing, r.failed) == (2, [], [])
    assert (lcsc.asked, taobao.asked) == (["C1"], ["11/红"])
    again = sync_images(client, lcsc, taobao)
    assert (again.uploaded, len(client.uploads)) == (0, 2)


def test_a_picture_added_while_running_is_kept(client, tmp_path):
    part = client.part("C1", lcsc=["C1"])
    pictures = Pictures(tmp_path, C1="C1_szlcsc.jpg")

    def slow(code):
        next(row for row in client.rows["part/"] if row["pk"] == part["pk"])["image"] = "/media/mine.jpg"
        return pictures(code)

    r = sync_images(client, slow, Pictures(tmp_path))
    assert (r.uploaded, client.uploads, r.missing, r.failed) == (0, [], [], [])


def test_the_lcsc_code_comes_from_the_supplier_part_then_the_ipn(client, tmp_path):
    client.part("改过的编号", lcsc=["C1"])
    client.part("C2", taobao=["22"])
    client.part("C999", lcsc=["C3"])
    lcsc = Pictures(tmp_path, C1="C1_szlcsc.jpg", C2="C2_szlcsc.jpg", C3="C3_szlcsc.jpg", C999="C999_szlcsc.jpg")
    assert sync_images(client, lcsc, Pictures(tmp_path)).uploaded == 3
    assert [name for _, name, _ in client.uploads] == ["C1_szlcsc.jpg", "C2_szlcsc.jpg", "C3_szlcsc.jpg"]


def test_other_numbers_of_the_lcsc_supplier_are_not_taken_for_c_codes(client, tmp_path):
    client.part("C1", lcsc=["旧编号"])
    lcsc = Pictures(tmp_path, C1="C1_szlcsc.jpg")
    sync_images(client, lcsc, Pictures(tmp_path))
    assert lcsc.asked == ["C1"]


def test_the_taobao_picture_is_used_only_when_lcsc_has_none(client, tmp_path):
    client.part("C1", taobao=["11"])
    client.part("C2", taobao=["22"])
    client.part("C3")
    lcsc = Pictures(tmp_path, C1=None, C2=Unavailable)
    taobao = Pictures(tmp_path, **{"11": "a.png", "22": "b.png"})
    r = sync_images(client, lcsc, taobao)
    assert client.uploads == [("C1", "C1_taobao.png", b"11")]
    assert (r.missing, r.failed) == (["C3"], ["C2"])


def test_the_first_purchase_with_a_picture_is_used(client, tmp_path):
    # 供应商零件的主键顺序与购买顺序相反，只按主键排会选错
    client.part("TB-1", tmall=["34", "33"], taobao=["32", "31"])
    client.buy("31", "2025-03-01")
    client.buy("33", "2024-05-01", "18:00:00")
    client.buy("32", "2024-05-01", "09:00:00")
    client.buy("31", "2023-01-01")
    client.buy("31", "2026-01-01")
    taobao = Pictures(tmp_path, **{"31": None, "32": "b.jpg", "33": "c.jpg", "34": "d.jpg"})
    sync_images(client, Pictures(tmp_path), taobao)
    assert taobao.asked == ["31", "32"]
    assert client.uploads == [("TB-1", "TB-1_taobao.jpg", b"32")]


def test_an_order_placed_while_reading_the_lists_does_not_stop_the_run(client, tmp_path):
    client.part("TB-1", taobao=["31"])
    client.buy("31", "2024-01-01")
    read = client.list

    def list_while_importing(path, **params):
        rows = read(path, **params)
        if path in ("order/po/", "order/po-line/") and len(client.rows["order/po/"]) == 1:
            client.buy("31", "2025-01-01")
        return rows

    client.list = list_while_importing
    assert sync_images(client, Pictures(tmp_path), Pictures(tmp_path, **{"31": "a.jpg"})).uploaded == 1


def test_lines_of_a_deleted_order_are_ignored(client, tmp_path):
    client.part("TB-1", taobao=["31", "32"])
    client.buy("31", "2023-01-01")
    client.buy("32", "2024-01-01")
    client.rows["order/po/"].pop(0)
    sync_images(client, Pictures(tmp_path), Pictures(tmp_path, **{"31": "a.jpg", "32": "b.jpg"}))
    assert client.uploads == [("TB-1", "TB-1_taobao.jpg", b"32")]


def test_a_later_product_is_not_used_when_the_first_could_not_be_fetched(client, tmp_path):
    client.part("TB-1", taobao=["31", "32"])
    client.buy("31", "2024-01-01")
    client.buy("32", "2025-01-01")
    r = sync_images(client, Pictures(tmp_path), Pictures(tmp_path, **{"31": Unavailable, "32": "b.jpg"}))
    assert (client.uploads, r.failed) == ([], ["TB-1"])


def test_progress_counts_every_part(client, tmp_path):
    for n in range(3):
        client.part(f"C{n}")
    seen = []
    sync_images(client, Pictures(tmp_path), Pictures(tmp_path), lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]
