import io
import uuid

import pytest
from PIL import Image

from bom_ledger.accounts import ensure_accounts
from bom_ledger.image_sync import sync_images
from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.setup_data import ensure_category, ensure_supplier
from bom_ledger.taobao_orders import TAOBAO

pytestmark = pytest.mark.integration


def picture(kind):
    data = io.BytesIO()
    Image.new("RGB", (400, 300), "red").save(data, kind)
    return data.getvalue()


def test_missing_pictures_are_uploaded_once_with_the_importer_account(client, basics, tmp_path):
    importer = Client.connect(client.api.base_url, ensure_accounts(client, "test-owner", new_token=True).token)
    run = uuid.uuid4().int % 10**9
    category = ensure_category(client, "测试图片", basics.component_root)
    supplier = ensure_supplier(client, TAOBAO)
    codes = {f"C94{run:09d}": "JPEG", f"TB-{run}": "WEBP"}
    parts = {
        code: importer.post(
            "part/", {"name": code, "IPN": code, "description": "x", "category": category, "purchaseable": True}
        )["pk"]
        for code in codes
    }
    importer.post("company/part/", {"part": parts[f"TB-{run}"], "supplier": supplier, "SKU": str(run)})
    files = {f"C94{run:09d}": tmp_path / f"C94{run:09d}_szlcsc.jpg", str(run): tmp_path / "b.webp"}
    for path, kind in zip(files.values(), codes.values(), strict=True):
        path.write_bytes(picture(kind))

    assert sync_images(importer, files.get, files.get).uploaded == 2
    images = {code: client.get(f"part/{pk}/")["image"] for code, pk in parts.items()}
    assert images == {
        f"C94{run:09d}": f"/media/part_images/C94{run:09d}_szlcsc.jpg",
        f"TB-{run}": f"/media/part_images/TB-{run}_taobao.webp",
    }
    # 换成别的图再运行，已有的不变
    files[str(run)].write_bytes(picture("PNG"))
    assert sync_images(importer, files.get, files.get).uploaded == 0
    assert {code: client.get(f"part/{pk}/")["image"] for code, pk in parts.items()} == images
    with pytest.raises(InvenTreeError, match="400"):
        importer.upload(f"part/{parts[f'TB-{run}']}/", "image", "x.jpg", b"<html>")
