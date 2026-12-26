"""Which sidecar belongs to which photo. Google cuts, moves and numbers the names, and a
pair that is missed loses the photo's date and place."""
import pytest

from googlocal.handlers.photos import _coord, _truncate, pair_directory, sidecar_candidates, supplemental_key

NEW = ".supplemental-metadata"


@pytest.mark.parametrize("media, sidecar", [
    ("IMG_0003.JPG", "IMG_0003.JPG.json"),
    ("image(11).jpg", "image.jpg(11).json"),                     # the counter moves
    ("20160102.jpg", "20160102.json"),                           # uploaded without an extension
    ("IMG_0003.JPG", f"IMG_0003.JPG{NEW}.json"),
    ("IMG_0003(1).JPG", f"IMG_0003.JPG{NEW}(1).json"),
])
def test_a_pair(media, sidecar):
    assert pair_directory([media, sidecar]) == ({media: sidecar}, [])


def test_an_old_sidecar_name_is_cut_to_51_characters():
    long_name = "a_very_long_original_filename_from_a_camera_2019.jpg"
    assert len(_truncate(long_name)) == 51 and _truncate(long_name) in sidecar_candidates(long_name)
    assert _truncate("IMG_0003.JPG") == "IMG_0003.JPG.json"


@pytest.mark.parametrize("sidecar", ["Paper boat.jpg.json", f"Paper boat.jpg{NEW}.json"])
def test_an_edited_copy_uses_the_original_s_sidecar(sidecar):
    paired, unpaired = pair_directory(["Paper boat.jpg", "Paper boat-edited.jpg", sidecar])
    assert paired == {"Paper boat.jpg": sidecar, "Paper boat-edited.jpg": sidecar} and unpaired == []


def test_edited_in_other_languages():
    for name in ("foo-bearbeitet.jpg", "foo-modifié.jpg", "foo-edytowane.jpg"):
        assert "foo.jpg.json" in sidecar_candidates(name), name


def test_a_suffix_cut_short_still_pairs():
    media = "a-name-so-long-that-little-is-left-for-the-suffix.jpeg"
    assert pair_directory([media, media + ".s.json"]) == ({media: media + ".s.json"}, [])
    assert supplemental_key(media + ".supplem.json") == (media, None, False)


def test_a_sidecar_cut_inside_the_photo_s_name_pairs_only_when_unique():
    media = "The complete history of paper boats and how to fold every one of them, volume one, " \
            "with many pictures.mp4"
    sidecar = media[:90] + ".json"
    assert pair_directory([media, sidecar]) == ({media: sidecar}, [])
    twin = media.replace(".mp4", " part two.mp4")
    paired, unpaired = pair_directory([media, twin, sidecar])
    assert paired == {} and sorted(unpaired) == sorted([media, twin])


def test_what_has_no_sidecar_is_reported():
    """Among them the video half of a motion photo: Google describes only the still."""
    still, video = "MVIMG_0001.jpg", "MVIMG_0001.MP4"
    assert pair_directory(["orphan.jpg"]) == ({}, ["orphan.jpg"])
    assert pair_directory([still, video, still + NEW + ".json"]) == ({still: still + NEW + ".json"}, [video])


def test_zero_coordinates_mean_no_location():
    assert _coord(0.0) is None and _coord(None) is None and _coord(51.5) == 51.5
