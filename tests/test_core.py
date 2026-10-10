from collections import OrderedDict
from pathlib import Path

import pytest

from ini_to_prefab.core import ConversionOptions, PrefabBuilder, parse_ini


def test_parse_ini_preserves_first_value(tmp_path: Path):
    path = tmp_path / "sample.ini"
    path.write_bytes("[Root]\r\n._WndType=WndFrame\r\nWidth=100\r\nWidth=200\r\n".encode("gb18030"))
    data = parse_ini(path)
    assert data["Root"]["Width"] == "100"


def test_editbox_shape(tmp_path: Path):
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({"Root": {"._WndType": "WndFrame", "Width": "100", "Height": "100"},
                            "Edit": {"._WndType": "WndEdit", "._Parent": "Root", "Width": "80", "Height": "20",
                                      "Type": "2", "MaxLen": "12", "Password": "1", "$Placeholder": "hint"}})
    class Resolver:
        def resolve(self, image, frame):
            return None
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    types = [item.get("__type__") for item in objects]
    assert "cc.EditBox" in types
    names = [item.get("_name") for item in objects if item.get("__type__") == "cc.Node"]
    assert {"BACKGROUND_SPRITE", "TEXT_LABEL", "PLACEHOLDER_LABEL"}.issubset(names)


def test_scrollview_and_page_toggle_shape():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "100", "Height": "100", "PageCount": "2",
                  "Page_0": "PageA", "CheckBox_0": "TabA", "Page_1": "PageB", "CheckBox_1": "TabB"},
        "Scroll": {"._WndType": "WndScroll", "._Parent": "Root", "Width": "80", "Height": "80"},
        "Content": {"._WndType": "WndContainer", "._Parent": "Scroll", "Width": "80", "Height": "160"},
        "PageA": {"._WndType": "WndContainer", "._Parent": "Root", "Width": "40", "Height": "40"},
        "PageB": {"._WndType": "WndContainer", "._Parent": "Root", "Width": "40", "Height": "40"},
        "TabA": {"._WndType": "WndCheckBox", "._Parent": "Root", "Width": "20", "Height": "20"},
        "TabB": {"._WndType": "WndCheckBox", "._Parent": "Root", "Width": "20", "Height": "20"},
    })
    class Resolver:
        def resolve(self, image, frame):
            return None
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    types = [item.get("__type__") for item in objects]
    assert "cc.ScrollView" in types
    assert "cc.Layout" not in types
    assert not any(w["code"] == "scroll_content_missing" for w in report["warnings"])
    scroll = next(o for o in objects if o.get("__type__") == "cc.ScrollView")
    assert objects[scroll["content"]["__id__"]]["_name"] == "Content"
    assert "cc.ToggleObject" in types
    assert "cc.ToggleGroup" in types


def test_runtime_components_are_native_nodes():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "100", "Height": "100"},
        "Scene": {"._WndType": "WndScene", "._Parent": "Root", "Width": "40", "Height": "40", "EnableFrameMove": "1"},
        "Movie": {"._WndType": "WndMovie", "._Parent": "Root", "Width": "40", "Height": "40"},
        "Browser": {"._WndType": "WndWebView2", "._Parent": "Root", "Width": "40", "Height": "40", "$URL": "https://example.com"},
        "Effect": {"._WndType": "WndSFX", "._Parent": "Root", "Width": "0", "Height": "0", "SFXFile": "foo.pss", "Loop": "1"},
    })
    class Resolver:
        def resolve(self, image, frame):
            return None
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    types = [item.get("__type__") for item in objects]
    assert {"cc.MiniScene", "cc.VideoPlayer", "cc.WebView", "cc.SFX"}.issubset(types)

def test_image_dimensions_fall_back_to_sprite_frame():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "100", "Height": "100"},
        "Image": {"._WndType": "Image", "._Parent": "Root", "Image": "ui\\Image\\Test.UITex", "Frame": "0"},
    })

    class Resolver:
        def resolve(self, image, frame):
            return {"uuid": "frame-uuid", "atlas_uuid": "atlas-uuid", "width": 64, "height": 32}

    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    node = next(item for item in objects if item.get("__type__") == "cc.Node" and item.get("_name") == "Image")
    assert node["_contentSize"]["width"] == 64
    assert node["_contentSize"]["height"] == 32


@pytest.mark.parametrize('hidden_type', ['Handle', 'WndWindow'])
def test_page_callbacks_only_change_own_root_and_preserve_nested_state(hidden_type):
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Page_0": "PageA", "CheckBox_0": "TabA",
                 "Page_1": "PageB", "CheckBox_1": "TabB"},
        "TabA": {"._WndType": "WndCheckBox", "._Parent": "Root"},
        "TabB": {"._WndType": "WndCheckBox", "._Parent": "Root"},
        "PageA": {"._WndType": "WndWindow", "._Parent": "Root"},
        "PageB": {"._WndType": "WndWindow", "._Parent": "Root"},
        "HiddenChild": {"._WndType": hidden_type, "._Parent": "PageA", "LockShowAndHide": "1"},
        "Grandchild": {"._WndType": "WndWindow", "._Parent": "HiddenChild"},
        "Nested": {"._WndType": "WndWindow", "._Parent": "PageA",
                   "Page_0": "InnerA", "CheckBox_0": "InnerTabA",
                   "Page_1": "InnerB", "CheckBox_1": "InnerTabB"},
        "InnerTabA": {"._WndType": "WndCheckBox", "._Parent": "Nested"},
        "InnerTabB": {"._WndType": "WndCheckBox", "._Parent": "Nested"},
        "InnerA": {"._WndType": "WndWindow", "._Parent": "Nested"},
        "InnerB": {"._WndType": "WndWindow", "._Parent": "Nested"},
        "InnerChild": {"._WndType": "WndWindow", "._Parent": "InnerB"},
    })

    class Resolver:
        def resolve(self, image, frame):
            return None

    objects = PrefabBuilder("Root", sections, {"warnings": [], "errors": []}, Resolver()).build()
    nodes = {o["_name"]: o for o in objects if o.get("__type__") == "cc.Node"}
    bindings = {objects[o["node"]["__id__"]]["_name"]: o for o in objects
                if o.get("__type__") == "cc.ToggleObject"}
    for tab, shown in [("TabA", "PageA"), ("TabB", "PageB"),
                       ("InnerTabA", "InnerA"), ("InnerTabB", "InnerB")]:
        binding = bindings[tab]
        assert [objects[r["__id__"]]["_name"] for r in binding["activateList"]] == [shown]
        assert binding["deactivateList"] == []
    groups = {tab: objects[b["_toggle"]["__id__"]]["toggleGroup"] for tab, b in bindings.items()}
    assert groups["TabA"] == groups["TabB"]
    assert groups["InnerTabA"] == groups["InnerTabB"]
    assert groups["TabA"] != groups["InnerTabA"]

    def callback(tab, checked):
        objects[bindings[tab]['_toggle']['__id__']]['_N$isChecked'] = checked
        before = {name: node['_active'] for name, node in nodes.items()}
        own_page = objects[bindings[tab]['activateList'][0]['__id__']]['_name']
        for attr, active in [("activateList", checked), ("deactivateList", not checked)]:
            for ref in bindings[tab][attr]:
                objects[ref["__id__"]]["_active"] = active
        assert all(node['_active'] == before[name] for name, node in nodes.items() if name != own_page)

    callback("InnerTabA", False)
    callback("InnerTabB", True)
    callback("TabA", False)
    callback("TabB", True)
    callback("TabB", False)
    callback("TabA", True)
    assert nodes["PageA"]["_active"] is True
    assert nodes["PageB"]["_active"] is False
    assert nodes["HiddenChild"]["_active"] is False
    assert nodes["Grandchild"]["_active"] is True
    assert nodes["InnerA"]["_active"] is False
    assert nodes["InnerB"]["_active"] is True
    assert nodes["InnerChild"]["_active"] is True
