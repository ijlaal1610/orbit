from pathlib import Path

import pytest

from orbit.satdump_products import list_products, resolve_image_product


def test_lists_images_and_metadata_from_job_output(tmp_path):
    job_id = "a1b2c3d4e5f6"
    output = tmp_path / "job-" + Path(job_id)
    output.mkdir()
    (output / "image.png").write_bytes(b"png-data")
    (output / "telemetry.json").write_text('{"ok": true}', encoding="utf-8")
    (output / "unknown.bin").write_bytes(b"ignored")

    products = list_products(tmp_path, job_id)

    assert [item["name"] for item in products] == ["image.png", "telemetry.json"]
    assert products[0]["kind"] == "image"
    assert products[0]["preview_url"].endswith("/image.png")
    assert products[1]["kind"] == "data"


def test_rejects_path_traversal_and_non_image_files(tmp_path):
    job_id = "a1b2c3d4e5f6"
    output = tmp_path / f"job-{job_id}"
    output.mkdir()
    (output / "notes.txt").write_text("not an image", encoding="utf-8")

    with pytest.raises(ValueError):
        resolve_image_product(tmp_path, job_id, "../outside.png")
    with pytest.raises(FileNotFoundError):
        resolve_image_product(tmp_path, job_id, "notes.txt")


def test_does_not_follow_symlinked_products(tmp_path):
    job_id = "a1b2c3d4e5f6"
    output = tmp_path / f"job-{job_id}"
    output.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    (output / "link.png").symlink_to(outside)

    assert list_products(tmp_path, job_id) == []
    with pytest.raises(FileNotFoundError):
        resolve_image_product(tmp_path, job_id, "link.png")
