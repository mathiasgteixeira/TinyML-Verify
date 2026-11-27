"""Auditoria somente-leitura: dataset .npy, pesos C vs TFLite, anotações .atr, header h5.
Uso: python audit_data.py <dir_artefatos> <dir_scratch>
"""
import sys, os, re, json, hashlib
from collections import Counter
import numpy as np

A, S = sys.argv[1], sys.argv[2]
out = {}

def sha(p): return hashlib.sha256(open(p,'rb').read()).hexdigest()

# ---------- hashes ----------
hashes = {}
for root, _, files in os.walk(A):
    for fn in files:
        p = os.path.join(root, fn)
        if 'x_mitdb' in p and not fn.endswith(('.hea','RECORDS','ANNOTATORS')): pass
        hashes[os.path.relpath(p, A).replace('\\','/')] = sha(p)
out['sha256'] = hashes

# ---------- dataset ----------
d = {k: np.load(os.path.join(A,'dataset',k+'.npy'), allow_pickle=False) for k in ('X_train','y_train','X_test','y_test')}
ds = {}
for k,v in d.items():
    ds[k] = {'shape': list(v.shape), 'dtype': str(v.dtype), 'min': float(v.min()), 'max': float(v.max()),
             'mean': float(v.mean()), 'std': float(v.std())}
for k in ('y_train','y_test'):
    ds[k]['counts'] = {str(a): int(b) for a,b in zip(*np.unique(d[k], return_counts=True))}
Xtr, Xte, ytr, yte = d['X_train'], d['X_test'], d['y_train'], d['y_test']
# percentis
allx = np.concatenate([Xtr.ravel(), Xte.ravel()])
ds['percentiles_all'] = {str(p): float(np.percentile(allx,p)) for p in (0,0.1,1,50,99,99.9,100)}
ds['first100_train_label_counts'] = {str(a): int(b) for a,b in zip(*np.unique(ytr[:100], return_counts=True))}
# duplicatas / vazamento
def rowkeys(X): return [r.tobytes() for r in np.ascontiguousarray(X)]
ktr, kte = rowkeys(Xtr), rowkeys(Xte)
ctr = Counter(ktr); cte = Counter(kte)
ds['dup_rows_within_train'] = int(sum(c-1 for c in ctr.values() if c>1))
ds['dup_rows_within_test'] = int(sum(c-1 for c in cte.values() if c>1))
str_ = set(ktr)
ds['test_rows_identical_to_a_train_row'] = int(sum(1 for k in kte if k in str_))
# rótulos conflitantes para a mesma janela
lab = {}
for k,y in zip(ktr+kte, np.concatenate([ytr,yte])):
    lab.setdefault(k,set()).add(int(y))
ds['identical_windows_with_conflicting_labels'] = int(sum(1 for s in lab.values() if len(s)>1))
# janelas quase idênticas (deslocadas por poucas amostras) train x test: verificar por deslocamento de 1..3
# (amostra: primeiros 200 testes)
near = 0
trset = {}
for i,r in enumerate(Xtr): trset.setdefault(r[10:170].tobytes(), []).append(i)
for r in Xte:
    found=False
    for sh in range(-9,10):
        seg = r[10+sh:170+sh]
        if seg.tobytes() in trset: found=True; break
    near += found
ds['test_windows_sharing_160_sample_segment_with_train_shift_le9'] = int(near)

# quantização de entrada com metadados reais do tflite
meta = json.load(open(os.path.join(S,'tflite_meta.json')))
tin = meta['tensors'][meta['inputs'][0]]['quantization']
sc, zp = tin['scale'][0], tin['zero_point'][0]
q = np.clip(np.round(allx/sc)+zp, -128, 127)
ds['input_quant'] = {'scale': sc, 'zero_point': zp, 'real_range_representable': [(-128-zp)*sc, (127-zp)*sc],
    'q_min': int(q.min()), 'q_max': int(q.max()),
    'frac_samples_saturated_low': float(np.mean(np.round(allx/sc)+zp < -128)),
    'frac_samples_saturated_high': float(np.mean(np.round(allx/sc)+zp > 127)),
    'frac_samples_q_in_[-64,64]': float(np.mean((q>=-64)&(q<=64))),
    'frac_windows_all_q_in_[-64,64]': float(np.mean(np.all((np.clip(np.round(np.concatenate([Xtr,Xte])/sc)+zp,-128,127)>=-64)&(np.clip(np.round(np.concatenate([Xtr,Xte])/sc)+zp,-128,127)<=64),axis=1)))}
# calibração: faixa das 100 primeiras amostras
cal = Xtr[:100]
ds['calib_first100_range'] = [float(cal.min()), float(cal.max())]
out['dataset'] = ds

# ---------- pesos C vs TFLite ----------
arr = np.load(os.path.join(S,'tflite_meta_arrays.npz'))
name2idx = {t['name']: t['index'] for t in meta['tensors']}
def tfl(name): return arr['t%d' % name2idx[name]]
def parse_h(path):
    txt = open(path, encoding='utf-8', errors='replace').read()
    res = {}
    for m in re.finditer(r'(int8_t|int32_t)\s+(\w+)((?:\[\d+\])+)\s*=\s*\{(.*?)\};', txt, re.S):
        dims = [int(x) for x in re.findall(r'\[(\d+)\]', m.group(3))]
        vals = np.array([int(x) for x in re.findall(r'-?\d+', m.group(4))])
        res[m.group(2)] = (dims, vals)
    return res
h2 = parse_h(os.path.join(A,'verificacao','model_weights_2.h'))
h1 = parse_h(os.path.join(A,'verificacao','model_weights.h'))
cmp = {}
pairs = {'weights_layer1':'sequential/dense_1/MatMul','bias_layer1':'sequential/dense_1/BiasAdd/ReadVariableOp',
         'weights_layer2':'sequential/dense_2/MatMul','bias_layer2':'sequential/dense_2/BiasAdd/ReadVariableOp',
         'weights_output':'sequential/output/MatMul','bias_output':'sequential/output/BiasAdd/ReadVariableOp'}
for c,t in pairs.items():
    T = tfl(t)
    if c in h2:
        dims, vals = h2[c]
        cmp[c] = {'c_dims': dims, 'tflite_shape': list(T.shape), 'n_vals': int(vals.size),
                  'identical': bool(vals.size==T.size and np.array_equal(vals.reshape(T.shape), T))}
    else: cmp[c] = 'ausente em model_weights_2.h'
out['model_weights_2_vs_tflite'] = cmp
mw1 = {}
for k,(dims,vals) in h1.items():
    match = [t for t in pairs.values() if tfl(t).size==vals.size and np.array_equal(tfl(t).ravel(), vals)]
    mw1[k] = {'dims': dims, 'matches_tflite_tensor': match}
out['model_weights_h'] = mw1

# ---------- análise intervalar de acumuladores (semântica TFLite: sum w*(x - zp_in)) ----------
W1, W2, W3 = tfl(pairs['weights_layer1']).astype(np.int64), tfl(pairs['weights_layer2']).astype(np.int64), tfl(pairs['weights_output']).astype(np.int64)
def worst(W, lo, hi):
    pos = np.clip(W,0,None); neg = np.clip(W,None,0)
    return (pos*hi + neg*lo).sum(1), (pos*lo + neg*hi).sum(1)
iv = {}
mx,mn = worst(W1, 0, 255);   iv['L1_full_int8_offset_input_[0,255]'] = [int(mn.min()), int(mx.max())]
mx,mn = worst(W2, 0, 255);   iv['L2_full_int8_offset_input_[0,255]'] = [int(mn.min()), int(mx.max())]
mx,mn = worst(W3, 0, 255);   iv['OUT_full_int8_offset_input_[0,255]'] = [int(mn.min()), int(mx.max())]
iv['harness_layer2_bound_asserted'] = 516128; iv['harness_layer2_neuron_bound_asserted'] = 520192
iv['harness_output_bound_asserted'] = [258064, 260096]
iv['max_abs_weight'] = {'L1': int(np.abs(W1).max()), 'L2': int(np.abs(W2).max()), 'OUT': int(np.abs(W3).max())}
out['interval_analysis'] = iv

# ---------- anotações .atr (formato MIT) ----------
CODES = {1:'N',2:'L',3:'R',4:'a',5:'V',6:'F',7:'J',8:'A',9:'S',10:'E',11:'j',12:'/',13:'Q',14:'~',16:'|',18:'s',19:'T',
         20:'*',21:'D',22:'"',23:'=',24:'p',25:'B',26:'^',27:'t',28:'+',29:'u',30:'?',31:'!',32:'[',33:']',34:'e',35:'n',
         36:'@',37:'x',38:'f',39:'(',40:')',41:'r'}
def read_atr(p):
    b = np.fromfile(p, dtype='<u2'); i=0; t=0; anns=[]
    while i < len(b):
        w = int(b[i]); code = w>>10; dt = w & 0x3FF
        if w == 0: break
        if code == 59:  # SKIP
            hi, lo = int(b[i+1]), int(b[i+2]); skip = (hi<<16)|lo
            if skip >= 1<<31: skip -= 1<<32
            t += skip; i += 3; continue
        if code == 63:  # AUX
            n = dt; i += 1 + (n+1)//2; continue
        if code in (60,61,62): i += 1; continue
        t += dt; anns.append((t, CODES.get(code, f'?{code}'))); i += 1
    return anns
hdr_sig0 = {}
tot = Counter(); beats_in_window = Counter(); n_extracted = 0; per_rec = {}
for rec in open(os.path.join(A,'x_mitdb','RECORDS')).read().split():
    hea = open(os.path.join(A,'x_mitdb',rec+'.hea')).read().splitlines()
    nsamp = int(hea[0].split()[3]); hdr_sig0[rec] = hea[1].split()[-1]
    anns = read_atr(os.path.join(A,'x_mitdb',rec+'.atr'))
    c = Counter(s for _,s in anns); tot.update(c)
    valid = [(t,s) for t,s in anns if t-93>=0 and t+94<=nsamp]
    beats_in_window.update(s for _,s in valid); n_extracted += len(valid)
    per_rec[rec] = len(anns)
NORMAL = {'N','L','R','e','j'}
BEATS = {'N','L','R','B','A','a','J','S','V','r','F','e','j','n','E','/','f','Q','?'}
out['annotations'] = {'symbol_counts_all': dict(tot.most_common()),
    'symbols_in_valid_windows': dict(beats_in_window.most_common()),
    'n_windows_extracted_by_script_logic': n_extracted,
    'label0_count': int(sum(v for k,v in beats_in_window.items() if k in NORMAL)),
    'label1_count': int(sum(v for k,v in beats_in_window.items() if k not in NORMAL)),
    'label1_from_non_beat_symbols': {k:v for k,v in beats_in_window.items() if k not in NORMAL and k not in BEATS},
    'signal0_lead_per_record': hdr_sig0}

# ---------- h5: config keras embutida ----------
hb = open(os.path.join(A,'modelo_cardiaco_float32.h5'),'rb').read()
m = re.search(rb'\{"class_name": ?"Sequential".{0,6000}?\}\s*\}', hb, re.S) or re.search(rb'"keras_version"[^,}]*', hb)
kv = re.findall(rb'"keras_version": ?"([^"]+)"', hb); bk = re.findall(rb'"backend": ?"([^"]+)"', hb)
out['h5'] = {'keras_version': [x.decode() for x in set(kv)], 'backend': [x.decode() for x in set(bk)],
             'has_training_config': b'training_config' in hb,
             'layer_names_found': sorted(set(x.decode() for x in re.findall(rb'"name": ?"(dense_1|dense_2|output|flatten|input_layer[^"]*)"', hb)))}

json.dump(out, open(os.path.join(S,'audit_data.json'),'w'), indent=1, default=str)
print(json.dumps({k:v for k,v in out.items() if k!='sha256'}, indent=1, default=str))
