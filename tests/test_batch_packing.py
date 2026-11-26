from ini_to_prefab import batch_atlas_packing as packing


def test_layout_preserves_shared_regions_when_separate_rectangles_exceed_page(monkeypatch):
    monkeypatch.setattr(packing, 'PAGE_SIZE', 16)
    first = (20, 60, 12, 16)
    second = (24, 60, 12, 16)
    warnings = []

    positions, size = packing._layout([first, second], warnings.append)

    assert positions == {first: (0, 0), second: (4, 0)}
    assert size == (16, 16)
    assert warnings == ['重新排列无法装入单页，采用源图集中各帧的相对位置']


def test_names_are_reserved_by_empty_frames_before_cropping(tmp_path):
    source = tmp_path / 'Sheet.UITex'
    source.with_suffix('.txt').write_text(
        '0\t0\t0\t0\t0\t图.tga\n'
        '1\t0\t0\t1\t1\t图.tga\n',
        encoding='gbk',
    )
    warnings = []
    names = packing._frame_names(source, 2, 'Sheet', warnings.append)
    assert names == {0: 'Sheet_tu.png', 1: 'Sheet_tu_1.png'}
    assert warnings == ['第 1 帧的图素名重复，改为 Sheet_tu_1.png']


def test_pack_preserves_frame_ids_and_rgba_pixels_with_reused_rectangles(tmp_path, monkeypatch):
    from PIL import Image

    source = tmp_path / '输入' / '面板' / '图集.UITex'
    source.parent.mkdir(parents=True)
    source.touch()
    source.with_suffix('.txt').write_text(
        'Farme\tLeft\tTop\tWidth\tHigh\tFile\n'
        '0\t1\t0\t2\t2\t子图\\背景.tga\n'
        '2\t1\t0\t2\t2\t背景.tga\n',
        encoding='gbk',
    )
    with Image.new('RGBA', (3, 2)) as original:
        original.putdata([(10, 20, 30, 255), (15, 30, 45, 0), (15, 30, 35, 1),
                          (20, 40, 60, 255), (25, 50, 75, 128), (30, 60, 90, 255)])
        original.save(source.parent / 'different.tga')
        expected_pixels = original.crop((1, 0, 3, 2)).tobytes()
    frames = [{'nLeft': 1, 'nTop': 0, 'nWidth': width, 'nHeight': 2} for width in (2, 0, 2)]
    monkeypatch.setattr(packing, '_read_uitex', lambda _: {
        'header': {'tga_filename': 'different.tga'}, 'frames': frames,
        'animations': [[{'frame_index': 1, 'interval_ms': 80}, {'frame_index': 2, 'interval_ms': 120}]],
    })
    warnings = []

    result = packing.pack_uitex(source, source.parent.parent, tmp_path / '输出', warn=warnings.append)

    assert result['empty_frames'] == [1]
    first, second, animations = result['entries']
    assert first['name'] == '面板_图集_beijing.png'
    assert second['name'] == '面板_图集_beijing_2.png'
    assert (first['frame'], second['frame']) == (0, 2)
    assert first['rect'] == second['rect']
    assert animations == {'name': 'animates', 'animates': {'0': [
        {'frame': 1, 'interval': 80}, {'frame': 2, 'interval': 120},
    ]}}
    x, y = first['rect']['x'], first['rect']['y']
    with Image.open(result['base'].with_suffix('.png')) as sheet:
        assert sheet.crop((x, y, x + 2, y + 2)).tobytes() == expected_pixels
        assert not result['base'].with_suffix('.ktx').exists()
        assert not result['base'].with_suffix('.ktx.meta').exists()
    assert [cut.name for cut in result['cuts']] == [first['name'], second['name']]
    for cut in result['cuts']:
        with Image.open(cut) as frame:
            assert frame.size == (2, 2)
            assert frame.tobytes() == expected_pixels
    assert warnings == ['第 2 帧的图素名重复，改为 面板_图集_beijing_2.png']
