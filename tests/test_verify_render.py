import numpy as np
from PIL import Image
from verify_render import compare_images


def save(path, array):
    Image.fromarray(array).save(path)
    return path


def test_empty_images_are_not_visual_passes(tmp_path):
    image=np.zeros((1,1,4),dtype=np.uint8)
    result=compare_images(save(tmp_path/'a.png',image),save(tmp_path/'b.png',image))
    assert result['empty_status']=='both_empty'
    assert result['alpha_iou'] is None
    assert result['acceptance']=='not_evaluated'


def test_canvas_detects_offset_while_content_mode_explicitly_ignores_position(tmp_path):
    a=np.zeros((10,10,4),dtype=np.uint8);b=a.copy()
    a[1:3,1:3]=255;b[5:7,5:7]=255
    p=save(tmp_path/'a.png',a);q=save(tmp_path/'b.png',b)
    assert compare_images(p,q)['alpha_iou']==0
    content=compare_images(p,q,mode='content')
    assert content['alpha_iou']==1 and content['position_assessed'] is False


def test_extra_candidate_region_is_compared_and_diff_remains_visible(tmp_path):
    a=np.full((2,2,4),255,dtype=np.uint8)
    b=np.full((2,3,4),255,dtype=np.uint8)
    result=compare_images(save(tmp_path/'a.png',a),save(tmp_path/'b.png',b),tmp_path/'diff.png')
    assert result['compared_size']==[3,2]
    assert result['alpha_iou']==2/3 and result['rmse']>0
    assert np.asarray(Image.open(tmp_path/'diff.png'))[:,:,3].max()==255


def test_rmse_uses_non_overflowing_square(tmp_path):
    a=np.zeros((1,1,4),dtype=np.uint8);a[:,:,3]=255
    b=np.full((1,1,4),255,dtype=np.uint8)
    result=compare_images(save(tmp_path/'a.png',a),save(tmp_path/'b.png',b))
    assert abs(result['rmse']-(3*255**2/4)**0.5)<1e-8
