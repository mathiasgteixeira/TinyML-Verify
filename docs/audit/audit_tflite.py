"""Leitor mínimo (somente leitura) do schema TFLite via FlatBuffers, sem TensorFlow.
Uso: python audit_tflite.py <modelo.tflite> <saida.json>
"""
import json, struct, sys, hashlib
import numpy as np

TT = {0:'FLOAT32',1:'FLOAT16',2:'INT32',3:'UINT8',4:'INT64',5:'STRING',6:'BOOL',7:'INT16',9:'INT8',10:'FLOAT64'}
TT_NP = {0:np.float32,2:np.int32,3:np.uint8,4:np.int64,7:np.int16,9:np.int8}
OPS = {0:'ADD',6:'DEQUANTIZE',9:'FULLY_CONNECTED',14:'LOGISTIC',19:'RELU',22:'RESHAPE',25:'SOFTMAX',114:'QUANTIZE'}
ACT = {0:'NONE',1:'RELU',2:'RELU_N1_TO_1',3:'RELU6',4:'TANH',5:'SIGN_BIT'}

class FB:
    def __init__(s, b): s.b = b
    def u8(s,o): return s.b[o]
    def i8(s,o): return struct.unpack_from('<b',s.b,o)[0]
    def u16(s,o): return struct.unpack_from('<H',s.b,o)[0]
    def i32(s,o): return struct.unpack_from('<i',s.b,o)[0]
    def u32(s,o): return struct.unpack_from('<I',s.b,o)[0]
    def field(s, t, i):
        vt = t - s.i32(t); vsz = s.u16(vt)
        fo = 4 + 2*i
        if fo >= vsz: return None
        off = s.u16(vt+fo)
        return None if off == 0 else t + off
    def ref(s, p): return p + s.u32(p)
    def table(s,t,i):
        p = s.field(t,i); return None if p is None else s.ref(p)
    def vec(s,t,i):
        p = s.field(t,i)
        if p is None: return None
        v = s.ref(p); return (v+4, s.u32(v))
    def vec_np(s,t,i,dt):
        r = s.vec(t,i)
        if r is None: return None
        st,n = r; return np.frombuffer(s.b, dtype=dt, count=n, offset=st)
    def vec_tables(s,t,i):
        r = s.vec(t,i)
        if r is None: return []
        st,n = r; return [s.ref(st+4*k) for k in range(n)]
    def string(s,t,i):
        r = s.vec(t,i)
        if r is None: return None
        st,n = r; return bytes(s.b[st:st+n]).decode()
    def scalar(s,t,i,fmt,default):
        p = s.field(t,i)
        return default if p is None else struct.unpack_from('<'+fmt,s.b,p)[0]

def main(path, out):
    b = open(path,'rb').read()
    f = FB(b)
    root = f.ref(0)
    res = {'file': path, 'sha256': hashlib.sha256(b).hexdigest(), 'size': len(b),
           'identifier': b[4:8].decode(errors='replace'),
           'schema_version': f.scalar(root,0,'I',0),
           'description': f.string(root,3)}
    opcodes = []
    for oc in f.vec_tables(root,1):
        dep = f.scalar(oc,0,'b',0); bc = f.scalar(oc,3,'i',0)
        code = max(dep,bc)
        opcodes.append({'code':code,'name':OPS.get(code,str(code)),'version':f.scalar(oc,2,'i',1)})
    res['operator_codes'] = opcodes
    buffers = f.vec_tables(root,4)
    sgs = f.vec_tables(root,2)
    res['n_subgraphs'] = len(sgs)
    sg = sgs[0]
    tensors=[]; arrays={}
    for ti,t in enumerate(f.vec_tables(sg,0)):
        shape = f.vec_np(t,0,'<i4'); typ = f.scalar(t,1,'b',0); buf = f.scalar(t,2,'I',0)
        name = f.string(t,3); q = f.table(t,4)
        qd = None
        if q is not None:
            sc = f.vec_np(q,2,'<f4'); zp = f.vec_np(q,3,'<i8')
            mn = f.vec_np(q,0,'<f4'); mx = f.vec_np(q,1,'<f4')
            qd = {'scale': None if sc is None else [float(x) for x in sc],
                  'zero_point': None if zp is None else [int(x) for x in zp],
                  'min': None if mn is None else [float(x) for x in mn],
                  'max': None if mx is None else [float(x) for x in mx],
                  'quantized_dimension': f.scalar(q,6,'i',0)}
        data = None
        if buf < len(buffers):
            d = f.vec_np(buffers[buf],0,np.uint8)
            if d is not None and len(d) and typ in TT_NP:
                data = np.frombuffer(d.tobytes(), dtype=TT_NP[typ]).reshape([int(x) for x in shape])
                arrays[ti] = data
        tensors.append({'index':ti,'name':name,'shape':[int(x) for x in shape] if shape is not None else None,
                        'dtype':TT.get(typ,str(typ)),'buffer':buf,'has_data':data is not None,'quantization':qd,
                        'data_min': None if data is None else float(data.min()),
                        'data_max': None if data is None else float(data.max())})
    res['tensors']=tensors
    res['inputs']=[int(x) for x in f.vec_np(sg,1,'<i4')]
    res['outputs']=[int(x) for x in f.vec_np(sg,2,'<i4')]
    ops=[]
    for o in f.vec_tables(sg,3):
        oi = f.scalar(o,0,'I',0)
        ins=[int(x) for x in f.vec_np(o,1,'<i4')]; outs=[int(x) for x in f.vec_np(o,2,'<i4')]
        opt_t = f.scalar(o,3,'B',0); opt = f.table(o,4); extra={}
        if opcodes[oi]['name']=='FULLY_CONNECTED' and opt is not None:
            extra = {'fused_activation': ACT.get(f.scalar(opt,0,'b',0)),
                     'weights_format': f.scalar(opt,1,'b',0),
                     'keep_num_dims': bool(f.scalar(opt,2,'B',0)),
                     'asymmetric_quantize_inputs': bool(f.scalar(opt,3,'B',0))}
        ops.append({'op':opcodes[oi]['name'],'inputs':ins,'outputs':outs,'options_type':opt_t,'options':extra})
    res['operators']=ops
    # metadata (ex.: min_runtime_version)
    md=[]
    for m in f.vec_tables(root,6):
        name=f.string(m,0); bi=f.scalar(m,1,'I',0)
        d=f.vec_np(buffers[bi],0,np.uint8)
        md.append({'name':name,'value': None if d is None else bytes(d).rstrip(b'\0').decode(errors='replace')})
    res['metadata']=md
    json.dump(res, open(out,'w'), indent=1)
    np.savez(out.replace('.json','_arrays.npz'), **{f't{k}':v for k,v in arrays.items()})
    print(json.dumps({k:res[k] for k in ('sha256','size','identifier','schema_version','description','operator_codes','inputs','outputs','metadata','n_subgraphs')}, indent=1))
    for t in tensors: print(t['index'], t['name'], t['shape'], t['dtype'], 'data' if t['has_data'] else '-', json.dumps(t['quantization'])[:300] if t['quantization'] else None)
    for o in ops: print(o)

if __name__=='__main__':
    main(sys.argv[1], sys.argv[2])
