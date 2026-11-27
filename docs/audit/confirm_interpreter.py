"""Confirma, com tf.lite.Interpreter, os metadados extraídos por audit_tflite.py
e testa o carregamento do modelo float32. Somente leitura sobre artefatos/.
Uso: python confirm_interpreter.py <artefatos> <tflite_meta.json> <saida.json>
"""
import json, os, sys
import numpy as np
import tensorflow as tf

A, META, OUT = sys.argv[1:4]
meta = json.load(open(META))
res = {'tensorflow': tf.__version__}
try:
    import keras; res['keras'] = keras.__version__
except Exception as e:
    res['keras'] = repr(e)

it = tf.lite.Interpreter(model_path=os.path.join(A, 'modelo_cardiaco_int8.tflite'))
it.allocate_tensors()
def det(d):
    qp = d['quantization_parameters']
    return {'index': int(d['index']), 'name': d['name'], 'shape': d['shape'].tolist(), 'dtype': np.dtype(d['dtype']).name,
            'scale': [float(x) for x in qp['scales']], 'zero_point': [int(x) for x in qp['zero_points']],
            'quantized_dimension': int(qp['quantized_dimension'])}
res['input'] = [det(d) for d in it.get_input_details()]
res['output'] = [det(d) for d in it.get_output_details()]

# comparação com o parser FlatBuffers, tensor a tensor
mism = []
for d in it.get_tensor_details():
    i = d['index']; m = meta['tensors'][i]; qp = d['quantization_parameters']
    if m['name'] != d['name'] or m['shape'] != d['shape'].tolist(): mism.append((i, 'name/shape')); continue
    if m['quantization'] and m['quantization']['scale']:
        if not np.allclose(m['quantization']['scale'], qp['scales'], rtol=0, atol=0): mism.append((i, 'scale'))
        if m['quantization']['zero_point'] != [int(x) for x in qp['zero_points']]: mism.append((i, 'zp'))
        if m['quantization']['quantized_dimension'] != int(qp['quantized_dimension']): mism.append((i, 'qdim'))
res['flatbuffer_parser_vs_interpreter_mismatches'] = mism
res['n_tensors'] = len(it.get_tensor_details())
ops = it._get_ops_details()
res['ops'] = [o['op_name'] for o in ops]

# inferência INT8 sobre X_test (referência TFLite Python) e float32 (.h5)
Xte = np.load(os.path.join(A, 'dataset', 'X_test.npy')); yte = np.load(os.path.join(A, 'dataset', 'y_test.npy'))
inp, out = it.get_input_details()[0], it.get_output_details()[0]
s_in, z_in = inp['quantization']; s_out, z_out = out['quantization']
q_out = []
for x in Xte:
    q = np.clip(np.round(x / s_in) + z_in, -128, 127).astype(np.int8).reshape(inp['shape'])
    it.set_tensor(inp['index'], q); it.invoke()
    q_out.append(int(it.get_tensor(out['index'])[0, 0]))
q_out = np.array(q_out); p_int8 = (q_out - z_out) * s_out
res['int8_test_accuracy'] = float(np.mean((p_int8 >= 0.5) == yte))
res['int8_output_q_range'] = [int(q_out.min()), int(q_out.max())]

try:
    m = tf.keras.models.load_model(os.path.join(A, 'modelo_cardiaco_float32.h5'), compile=False)
    p32 = m.predict(Xte[..., None], verbose=0).ravel()
    res['h5_load'] = 'ok'
    res['float32_test_accuracy'] = float(np.mean((p32 >= 0.5) == yte))
    d = np.abs(p32 - p_int8)
    res['abs_diff_prob_float32_vs_int8'] = {'max': float(d.max()), 'mean': float(d.mean()), 'p99': float(np.percentile(d, 99))}
    res['class_disagreements'] = int(np.sum((p32 >= 0.5) != (p_int8 >= 0.5)))
except Exception as e:
    res['h5_load'] = 'FALHOU: ' + repr(e)

json.dump(res, open(OUT, 'w'), indent=1)
print(json.dumps(res, indent=1))
