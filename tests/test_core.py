from collections import OrderedDict
from pathlib import Path

import pytest

from ini_to_prefab.core import ConversionOptions, PrefabBuilder, parse_ini


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return None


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


def _layout_for(objects, node_name):
    node_id = next(i for i, item in enumerate(objects)
                   if item.get("__type__") == "cc.Node" and item.get("_name") == node_name)
    return next(item for item in objects
                if item.get("__type__") == "cc.Layout" and item["node"] == {"__id__": node_id})


@pytest.mark.parametrize("handle_type", ["1", "2", "3", "4", "6"])
def test_handle_flow_layout_without_measurements_preserves_type_three_wrap(handle_type):
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "200", "Height": "100"},
        "Handle": {"._WndType": "Handle", "._Parent": "Root", "Width": "100", "Height": "40",
                    "HandleType": handle_type, "RowSpacing": "7", "RowReverse": "1"},
        "Child": {"._WndType": "WndWindow", "._Parent": "Handle", "Width": "20", "Height": "10"},
    })
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    if handle_type in {"1", "2", "4"}:
        assert not any(obj["__type__"] == "cc.Layout" for obj in objects)
        assert any(w["code"] == "hd_wrap_static" for w in report["warnings"])
        return
    layout = _layout_for(objects, "Handle")
    assert layout["_N$layoutType"] == (4 if handle_type == "3" else 3)
    assert layout["_N$startAxis"] == 0
    assert layout["_N$spacingY"] == 7
    if handle_type == "3":
        assert layout["_wrapRowReverse"] == 1 and layout["_N$verticalDirection"] == 1
        assert any(w["code"] == "hd_wrap_partial" for w in report["warnings"])
    else:
        assert layout["_N$verticalDirection"] == 0
    assert layout["_resize"] == 0


def test_handle_tree_layout_and_zero_type_behavior():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame"},
        "Tree": {"._WndType": "Handle", "._Parent": "Root", "HandleType": "5", "AutoSize": "1"},
        "Plain": {"._WndType": "Handle", "._Parent": "Root", "HandleType": "0"},
    })
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    assert _layout_for(objects, "Tree")["_N$layoutType"] == 2
    assert _layout_for(objects, "Tree")["_resize"] == 1
    assert not any(item.get("__type__") == "cc.Layout" and item["node"] == {"__id__": next(
        i for i, value in enumerate(objects) if value.get("__type__") == "cc.Node" and value.get("_name") == "Plain")}
                       for item in objects)


def test_layout_keeps_baked_stable_rect_transform_when_component_is_added():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "200", "Height": "100"},
        "Handle": {"._WndType": "Handle", "._Parent": "Root", "Width": "100", "Height": "40", "HandleType": "3"},
        "Child": {"._WndType": "WndWindow", "._Parent": "Handle", "Width": "20", "Height": "10"},
    })
    rectangle = {"x": 10, "y": 20, "w": 100, "h": 40}
    layout = {"clipOwners": [], "snapshots": [{"nodes": []}], "nodes": {
        "Root": {"status": "final", "rect": {"x": 0, "y": 0, "w": 200, "h": 100}, "parentRect": None},
        "Handle": {"status": "final", "rect": rectangle, "parentRect": {"x": 0, "y": 0, "w": 200, "h": 100}},
        "Child": {"status": "final", "rect": {"x": 12, "y": 24, "w": 20, "h": 10}, "parentRect": rectangle},
    }}
    objects = PrefabBuilder("Root", sections, report, Resolver(), layout_facts=layout).build()
    handle = next(item for item in objects if item.get("__type__") == "cc.Node" and item.get("_name") == "Handle")
    assert handle["_trs"]["array"][:2] == [-40.0, 10.0]
    assert _layout_for(objects, "Handle")["_resize"] == 0


@pytest.mark.parametrize("size_fields", [{"Width": "100", "Height": "30", "AutoSize": "1"}, {}])
def test_autosize_single_row_handle_uses_horizontal_container_and_left_anchor(size_fields):
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "200", "Height": "100"},
        "Handle": {"._WndType": "Handle", "._Parent": "Root", "Left": "20",
                    "Top": "30", "HandleType": "3", **size_fields,
                    "IgnoreInvisibleChild": "1", "HAlign": "0", "VAlign": "1", "ContentVAlign": "1"},
        "A": {"._WndType": "Text", "._Parent": "Handle", "Width": "40", "Height": "20"},
        "B": {"._WndType": "Text", "._Parent": "Handle", "Width": "30", "Height": "20"},
    })
    facts = {"clipOwners": [], "snapshots": [{"nodes": []}], "nodes": {
        "Root": {"status": "final", "rect": {"x": 0, "y": 0, "w": 200, "h": 100}, "parentRect": None},
        "Handle": {"status": "final", "rect": {"x": 20, "y": 30, "w": 70, "h": 30},
                   "parentRect": {"x": 0, "y": 0, "w": 200, "h": 100}},
        "A": {"status": "final", "rect": {"x": 20, "y": 35, "w": 40, "h": 20}, "parentRect": {"x": 20, "y": 30, "w": 70, "h": 30}},
        "B": {"status": "final", "rect": {"x": 60, "y": 35, "w": 30, "h": 20}, "parentRect": {"x": 20, "y": 30, "w": 70, "h": 30}},
    }}
    objects = PrefabBuilder("Root", sections, report, Resolver(), layout_facts=facts).build()
    handle = next(o for o in objects if o.get("__type__") == "cc.Node" and o.get("_name") == "Handle")
    layout = _layout_for(objects, "Handle")
    assert layout["_N$layoutType"] == 1
    assert layout["_resize"] == 1
    assert handle["_anchorPoint"] == {"__type__": "cc.Vec2", "x": 0, "y": 0.5}
    assert handle["_trs"]["array"][:2] == [-80.0, 5.0]
    assert not any(w["code"] == "layout_component_partial" and w["node"] == "Handle"
                   for w in report["warnings"])


@pytest.mark.parametrize("size_fields", [{"Width": "100", "Height": "50", "AutoSize": "1"}, {}])
def test_autosize_multiline_handle_retains_grid_approximation(size_fields):
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "200", "Height": "100"},
        "Handle": {"._WndType": "Handle", "._Parent": "Root", "HandleType": "3", **size_fields},
        "A": {"._WndType": "Text", "._Parent": "Handle", "Width": "80", "Height": "20"},
        "B": {"._WndType": "Text", "._Parent": "Handle", "Width": "30", "Height": "20"},
    })
    facts = {"clipOwners": [], "snapshots": [{"nodes": []}], "nodes": {
        "Root": {"status": "final", "rect": {"x": 0, "y": 0, "w": 200, "h": 100}, "parentRect": None},
        "Handle": {"status": "final", "rect": {"x": 0, "y": 0, "w": 100, "h": 50}, "parentRect": {"x": 0, "y": 0, "w": 200, "h": 100}},
        "A": {"status": "final", "rect": {"x": 0, "y": 0, "w": 80, "h": 20}, "parentRect": {"x": 0, "y": 0, "w": 100, "h": 50}},
        "B": {"status": "final", "rect": {"x": 0, "y": 25, "w": 30, "h": 20}, "parentRect": {"x": 0, "y": 0, "w": 100, "h": 50}},
    }}
    objects = PrefabBuilder("Root", sections, report, Resolver(), layout_facts=facts).build()
    layout = _layout_for(objects, "Handle")
    assert layout["_N$layoutType"] == 3
    assert any(w["code"] == "layout_component_partial" and w["node"] == "Handle"
               and "retained Grid" in w["reason"] for w in report["warnings"])


def test_autosize_single_row_allows_different_height_centered_image():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "200", "Height": "100"},
        "Handle": {"._WndType": "Handle", "._Parent": "Root", "Width": "161", "Height": "30",
                    "HandleType": "3", "AutoSize": "1", "IgnoreInvisibleChild": "1"},
        "Text": {"._WndType": "Text", "._Parent": "Handle", "Width": "105", "Height": "17"},
        "Point": {"._WndType": "Text", "._Parent": "Handle", "Width": "32", "Height": "17"},
        "Image": {"._WndType": "Image", "._Parent": "Handle", "Width": "24", "Height": "24"},
    })
    facts = {"clipOwners": [], "snapshots": [{"nodes": []}], "nodes": {
        "Root": {"status": "final", "rect": {"x": 0, "y": 0, "w": 200, "h": 100}, "parentRect": None},
        "Handle": {"status": "final", "rect": {"x": 19, "y": 30, "w": 161, "h": 30}, "parentRect": {"x": 0, "y": 0, "w": 200, "h": 100}},
        "Text": {"status": "final", "rect": {"x": 19, "y": 36.5, "w": 105, "h": 17}, "parentRect": {"x": 19, "y": 30, "w": 161, "h": 30}},
        "Point": {"status": "final", "rect": {"x": 124, "y": 36.5, "w": 32, "h": 17}, "parentRect": {"x": 19, "y": 30, "w": 161, "h": 30}},
        "Image": {"status": "final", "rect": {"x": 156, "y": 33, "w": 24, "h": 24}, "parentRect": {"x": 19, "y": 30, "w": 161, "h": 30}},
    }}
    objects = PrefabBuilder("Root", sections, report, Resolver(), layout_facts=facts).build()
    handle = next(o for o in objects if o.get("__type__") == "cc.Node" and o.get("_name") == "Handle")
    layout = _layout_for(objects, "Handle")
    assert layout["_N$layoutType"] == 1
    assert layout["_resize"] == 1
    assert handle["_anchorPoint"] == {"__type__": "cc.Vec2", "x": 0, "y": 0.5}
    assert not any(w["code"] == "layout_component_partial" and w["node"] == "Handle"
                   for w in report["warnings"])


def test_autosize_single_row_ignores_zero_height_placeholder():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame", "Width": "200", "Height": "100"},
        "Handle": {"._WndType": "Handle", "._Parent": "Root", "Width": "120", "Height": "30",
                    "HandleType": "3", "AutoSize": "1", "IgnoreInvisibleChild": "1"},
        "Text": {"._WndType": "Text", "._Parent": "Handle", "Width": "80", "Height": "17"},
        "Placeholder": {"._WndType": "Image", "._Parent": "Handle", "Width": "8", "Height": "0",
                         "Alpha": "0", "AutoSize": "0"},
        "Help": {"._WndType": "Text", "._Parent": "Handle", "Width": "40", "Height": "16"},
    })
    facts = {"clipOwners": [], "snapshots": [{"nodes": []}], "nodes": {
        "Root": {"status": "final", "rect": {"x": 0, "y": 0, "w": 200, "h": 100}, "parentRect": None},
        "Handle": {"status": "final", "rect": {"x": 10, "y": 30, "w": 120, "h": 30}, "parentRect": {"x": 0, "y": 0, "w": 200, "h": 100}},
        "Text": {"status": "final", "rect": {"x": 10, "y": 36.5, "w": 80, "h": 17}, "parentRect": {"x": 10, "y": 30, "w": 120, "h": 30}},
        "Placeholder": {"status": "final", "rect": {"x": 90, "y": 45, "w": 8, "h": 0}, "parentRect": {"x": 10, "y": 30, "w": 120, "h": 30}},
        "Help": {"status": "final", "rect": {"x": 98, "y": 37, "w": 40, "h": 16}, "parentRect": {"x": 10, "y": 30, "w": 120, "h": 30}},
    }}
    objects = PrefabBuilder("Root", sections, report, Resolver(), layout_facts=facts).build()
    layout = _layout_for(objects, "Handle")
    assert layout["_N$layoutType"] == 1
    assert any(o.get("__type__") == "cc.Node" and o.get("_name") == "Placeholder" for o in objects)


@pytest.mark.parametrize("container_type,expected_horizontal,expected_vertical", [
    ("1", 0, 1), ("2", 0, 0), ("3", 1, 1), ("4", 1, 0),
])
@pytest.mark.parametrize("column", ["0", "1"])
def test_wnd_container_layout_directions(container_type, column, expected_horizontal, expected_vertical):
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame"},
        "Container": {"._WndType": "WndContainer", "._Parent": "Root", "Width": "100", "Height": "50",
                       "ContainerType": container_type, "Column": column},
        "Child": {"._WndType": "WndWindow", "._Parent": "Container", "Width": "20", "Height": "10"},
    })
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    layout = _layout_for(objects, "Container")
    assert layout["_N$layoutType"] == 3
    assert layout["_N$startAxis"] == int(column)
    assert layout["_N$horizontalDirection"] == expected_horizontal
    assert layout["_N$verticalDirection"] == expected_vertical
    assert layout["_resize"] == 0


def test_wnd_container_mixed_decoration_only_lays_out_windows():
    report = {"warnings": [], "errors": []}
    sections = OrderedDict({
        "Root": {"._WndType": "WndFrame"},
        "Container": {"._WndType": "WndContainer", "._Parent": "Root", "ContainerType": "1"},
        "Child": {"._WndType": "WndWindow", "._Parent": "Container"},
        "Decoration": {"._WndType": "Image", "._Parent": "Container"},
    })
    objects = PrefabBuilder("Root", sections, report, Resolver()).build()
    assert not any(item.get("__type__") == "cc.Layout" and item["node"] == {"__id__": next(
        i for i, value in enumerate(objects) if value.get("__type__") == "cc.Node" and value.get("_name") == "Container")}
                       for item in objects)
    layout = _layout_for(objects, "Layout")
    layer = objects[layout["node"]["__id__"]]
    owner = objects[layer["_parent"]["__id__"]]
    assert owner["_name"] == "Container"
    assert [objects[r["__id__"]]["_name"] for r in layer["_children"]] == ["Child"]
    assert [objects[r["__id__"]]["_name"] for r in owner["_children"]] == ["Layout", "Decoration"]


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
