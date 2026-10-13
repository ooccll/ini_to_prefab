"""Serialize KGUI's pivot transforms using existing Cocos Node properties."""
import math


IDENTITY = (1., 0., 0., 1.)  # a,b,c,d; columns of a 2D linear matrix


def multiply(p, q):
    a,b,c,d=p; e,f,g,h=q
    return a*e+c*f,b*e+d*f,a*g+c*h,b*g+d*h


def inverse(m):
    a,b,c,d=m; det=a*d-b*c
    if abs(det)<1e-12: return None
    return d/det,-b/det,-c/det,a/det


def decompose(m):
    a,b,c,d=m; sx=math.hypot(a,b)
    if sx<1e-12:
        return math.atan2(-c,d), 0., math.hypot(c,d), 0.
    # Cocos uses R * diag(sx,sy) * [[1,tan(skewX)],[0,1]].
    return math.atan2(b,a), sx, (a*d-b*c)/sx, math.atan((a*c+b*d)/(sx*sx))


def apply_pivots(builder):
    objects=builder.objects
    def visit(i, parent_center, parent_pivot, parent_linear):
        node=objects[i]; arr=node['_trs']['array']
        center=(parent_center[0]+arr[0],parent_center[1]+arr[1])
        origin=node.get('_migrationOrigin',{})
        cfg=builder.sections.get(origin.get('section'),{}) if origin.get('kind')=='source' else {}
        try:
            px,py,sx,sy,angle=(float(cfg.get(k,default)) for k,default in (
                ('PivotX',.5),('PivotY',.5),('PivotScaleX',1.),('PivotScaleY',1.),('PivotRotate',0.)))
            if not all(math.isfinite(v) for v in (px,py,sx,sy,angle)): raise ValueError()
        except (ValueError,TypeError):
            builder.report['warnings'].append({'code':'pivot_invalid','node':node['_name']})
            px=py=.5; sx=sy=1.; angle=0.
        w,h=node['_contentSize']['width'],node['_contentSize']['height']
        pivot=(center[0]+(px-.5)*w,center[1]+(.5-py)*h)
        if origin.get('kind')=='source':
            # KGUI applies each local scale/rotation in screen axes AFTER its
            # parent's world transform. Cocos applies local then parent.
            c,s=math.cos(-angle),math.sin(-angle)
            own=(c*sx,s*sx,-s*sy,c*sy)
            desired=multiply(own,parent_linear)
            pinv=inverse(parent_linear)
            if own==IDENTITY:
                local=IDENTITY
            elif pinv is None:
                builder.report['warnings'].append({'code':'pivot_singular_parent','node':node['_name'],
                    'reason':'Local transform cannot be represented under a collapsed parent; inherited transform retained'})
                local=IDENTITY; desired=parent_linear
            else:
                local=multiply(pinv,desired)
                if max(abs(a-b) for a,b in zip(local,own))>1e-8:
                    builder.report['warnings'].append({'code':'nested_pivot_static_compensation','node':node['_name'],
                        'reason':'Local matrix compensates source transform order; revalidate if transformed ancestors are edited'})
            theta,lx,ly,skew=decompose(local)
            arr[5:9]=[math.sin(theta/2),math.cos(theta/2),lx,ly]
            node['_eulerAngles']['z']=math.degrees(theta)
            node['_skewX']=math.degrees(skew)
            if '_migrationAnchorOverride' in node:
                node['_anchorPoint'].update(**node['_migrationAnchorOverride'])
                del node['_migrationAnchorOverride']
            else:
                node['_anchorPoint'].update(x=px,y=1-py)
            if own!=IDENTITY:
                for ref in node['_components']:
                    comp=objects[ref['__id__']]
                    if comp['__type__']=='cc.Widget' and comp.get('_enabled'):
                        comp['_enabled']=False
                        builder.report['warnings'].append({'code':'pivot_widget_conflict','node':node['_name'],
                            'reason':'Preserve measured position; Widget sizing is not equivalent to source pivot behavior'})
        else:
            # Internal image renderer nodes carry image-only flips/rotation,
            # which must not affect source children or their hit rectangles.
            theta=math.radians(node['_eulerAngles']['z']);c,s=math.cos(theta),math.sin(theta)
            desired=multiply(parent_linear,(c*arr[7],s*arr[7],-s*arr[8],c*arr[8]))
        arr[0]=pivot[0]-parent_pivot[0];arr[1]=pivot[1]-parent_pivot[1]
        for ref in node['_children']:
            visit(ref['__id__'],center,pivot,desired)
    visit(objects[0]['data']['__id__'],(0.,0.),(0.,0.),IDENTITY)
