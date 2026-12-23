"""Descriptive A/B modes; never emit acceptance decisions."""
from engine import *
import re
from iq_metrics import band,rms,edge_metrics,texture_metrics
TYPES={k:k.title() for k in ('flat','texture','edge','general')}
TERMS=dict(mean='Mean Y′',min='Min Y′',max='Max Y′',sd='Spatial SD',clip_pct='Clipping (%)',bias='Bias',residual_sd='Residual SD',width='Edge Width (px)',contrast='Contrast',t50='Edge Position (px)',overshoot='Overshoot',undershoot='Undershoot',gain='Texture Gain',q='Residual q',band_rmse='Band RMSE',rmse='RMSE',band_rms='Band RMS',response='Texture Response',gain_error='Gain Error',sd_reduction_pct='Residual SD 감소율 (%)',variation_pct='Spatial SD 감소율 (%)',width_change_pct='Width 변화율 (%)',delta_abs_bias='Δ |Bias|',t50_shift_px='Edge Shift (px)',sigma_px='Gaussian σ (px)',band_change_pct='Band 변화율 (%)',contrast_loss_pp='Contrast Loss (%p)',contrast_retained_pct='Contrast 유지율 (%)',lower='Low Y′',upper='High Y′',t10='T10 (px)',t90='T90 (px)')
TERMS.update({'delta_'+k:'Δ '+v for k,v in TERMS.items() if k in ('mean','contrast','width','sd','t50','band_rms','response','bias','rmse','residual_sd')})
REASONS={'frame_alignment':'전역 정렬 근거 부족','local_alignment':'영역 정렬 근거 부족','clipping':'끝값 Pixel 초과','low_reference_band_energy':'Reference 신호 부족','unstable_plateau':'Edge 양쪽 밝기가 불안정합니다','low_or_reversed_contrast':'Contrast 부족 또는 법선 방향 반대','non_monotone':'Edge에 여러 밝기 변화가 있습니다','ambiguous_crossing':'Edge 교차점이 불명확합니다','reference_not_flat':'Reference 영역이 평탄하지 않습니다','secondary_structure':'복합 구조','pattern_flat_ambiguous':'Flat 분류 불확실','bypass_sd_below_1/255':'원본 잔차가 작아 비율 계산 불가','edge_position_mismatch':'Edge 위치 불일치','photometric_mismatch':'원본과 Reference 밝기 차이','General inspection only':'일반 영역은 단일 분석에서 확인하세요','insufficient_support':'영역 크기 또는 주변 화소 부족','zero_sd':'공간 변동이 없어 비율 계산 불가','printed_pattern':'인쇄 패턴','duplicate_pair_input':'동일 입력','bypass_width_below_0.25':'원본 Edge 폭 부족'}
CAND=dict(bypass='Original',weak='Weak NR',strong='Strong NR')
PALETTE={'Original':'#D1D5DB','Reference':'#34D399','Weak NR':'#38BDF8','Strong NR':'#F59E0B'}
def tint(name,i=0):
    return next((c for n,c in PALETTE.items() if name.startswith(n)),list(PALETTE.values())[i%4])
def why(s):
    return ' · '.join(REASONS.get(k,'측정 조건 미충족 (전문가 상세 Reference)') for k in re.split('[,|]',s) if k)
def exploratory(f,rois,mode,progress):
    if mode not in ('A','B') or f['sha'] != PUBLIC_SHA or Path(f['path']) != PUBLIC_PATH:raise ValueError('Published example required')
    validate(rois,f['size'])
    if not rois:raise ValueError('영역을 선택하세요.')
    if mode=='B' and f['depth']!=8:raise ValueError('16비트는 단일 분석으로 확인하세요.')
    verify([f])
    admit((56 if mode=='B' else 24)*math.prod(f['size'])+32*M)
    orig=f['y']
    extra,rows,base=[],[],{}
    for c,sigma in CANDIDATES[:1 if mode=='A' else 3]:
        progress(CAND[c])
        y=orig
        if sigma:
            y=gaussian_filter(orig,sigma,mode='reflect',truncate=4.)
            extra.append(dict(y=y,display=Image.fromarray(np.rint(y*255).astype('uint8')),depth=8,label=CAND[c]))
        for r in rois:
            k,kind=r['id'],r['kind']
            x,t,w,h=[r[j] for j in ('x','y','w','h')]
            a=y[t:t+h,x:x+w]
            v=dict(roi_id=k,kind=kind,candidate=c,sigma_px=sigma,scope=mode,status='DIAGNOSTIC_ONLY',eligible_for_summary=False,availability='measured',reason='',
                   mean=float(a.mean()),min=float(a.min()),max=float(a.max()),sd=float(a.std()),clip_pct=float(100*((a<=0)|(a>=1)).mean()))
            if kind=='edge':
                if (w,h)!=(43,43):v['reason']='insufficient_support'
                else:
                    m=edge_metrics(y,x+21,t+21,r['angle'])
                    m.pop('profile',None)
                    if m.get('reason'):v['reason']=m['reason']
                    else:v.update(m)
            elif kind=='texture':
                if (w,h)!=(64,64) or min(x,t)<8 or x+72>y.shape[1] or t+72>y.shape[0]:v['reason']='insufficient_support'
                else:
                    sig=band(y,x,t)
                    v['band_rms']=rms(sig)
                    if mode=='B':
                        rel=texture_metrics(sig,band(orig,x,t))
                        if rel.get('reason'):v['reason']=rel['reason']
                        else:v['response']=rel['gain']
            if v['reason']:v.update(availability='N/A')
            if not sigma:base[k]=v.copy()
            if mode=='B':
                b=base[k]
                for field in ('mean','sd','width','contrast','t50','overshoot','undershoot','band_rms','response'):
                    if field in v and field in b:v['delta_'+field]=v[field]-b[field]
                v['source_sd']=b['sd']
                v['variation_pct']=100*(1-v['sd']/b['sd']) if b['sd']>0 else None
                if not b['sd'] and not v['reason']:v['reason']='zero_sd'
                if 'band_rms' in b:
                    v['source_band_rms']=b['band_rms']
                    v['band_change_pct']=100*(v['band_rms']/b['band_rms']-1) if b['band_rms']>=.01 else None
                if 'width' in v and 'width' in b:
                    v['width_change_pct']=100*(v['width']/b['width']-1) if b['width']>=.25 else None
            rows.append(v)
    verify([f])
    return extra,rows

def metrics(kind,mode):
    if kind=='edge':return ['width','width_change_pct','contrast','t50_shift_px' if mode=='C' else 'delta_t50','overshoot','undershoot']
    if kind=='texture':return ['gain','q','band_rmse','gain_error'] if mode=='C' else ['band_rms','band_change_pct','response']
    if kind=='flat' and mode=='C':return ['residual_sd','bias','rmse','sd_reduction_pct']
    return ['sd','variation_pct','mean','clip_pct']
def explain(rows):
    first,last=rows[0],rows[-1]
    if last.get('reason'):return why(last['reason'])+' · 해당 지표의 측정 조건을 확인하세요.'
    if len(rows)==1:return '단일 영상에서 관측한 값입니다. 처리 전후를 보려면 NR 비교를 선택하세요.'
    if first['kind']=='texture' and type(last.get('gain')) in (float,int) and type(first.get('gain')) in (float,int):
        return f"Strong NR의 Texture Gain 변화량은 Original 대비 {last['gain']-first['gain']:+.5f}입니다."
    for key,title,sign in [('width_change_pct','Edge Width',1),('band_change_pct','Band RMS',1),('sd_reduction_pct','Residual SD',-1),('variation_pct','Spatial SD',-1),('delta_gain','Texture Gain',1)]:
        if key=='variation_pct' and first['kind'] not in ('flat','general'):continue
        v=last.get(key)
        if type(v) not in (float,int):continue
        v*=sign
        if v==0:return f'Strong NR과 Original의 {title} 값이 같습니다.'
        return f"Strong NR 적용 후 {title}가 Original 대비 {abs(v):.2f}% "+('증가했습니다.' if v>0 else '감소했습니다.')
    return '같은 ROI의 확대 영상과 함께 비교하세요.'
