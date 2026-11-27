import tensorflow as tf
import numpy as np
import os

print("=== Extraindo pesos do .tflite para C Header (Método por Nome Exato) ===")

model_path = 'modelo_cardiaco_int8.tflite'
output_dir = 'verificacao'
os.makedirs(output_dir, exist_ok=True)
output_path = os.path.join(output_dir, 'model_weights_2.h')

interpreter = tf.lite.Interpreter(model_path=model_path)
interpreter.allocate_tensors()
tensor_details = interpreter.get_tensor_details()

# Dicionário para armazenar os tensores encontrados
tensors_found = {}

print("Analisando tensores do modelo...")
for detail in tensor_details:
    name = detail['name']
    shape = detail['shape']
    dtype = detail['dtype']
    tensor_index = detail['index']
    
    try:
        tensor = interpreter.get_tensor(tensor_index)
    except ValueError:
        continue # Pula tensores temporários não alocados

    # Mapeamento EXATO dos nomes revelados pelo diagnóstico
    if name == 'sequential/dense_1/MatMul':
        tensors_found['w1'] = tensor
        print(f"  [OK] Pesos Camada 1 encontrados: {shape}")
    elif name == 'sequential/dense_1/BiasAdd/ReadVariableOp':
        tensors_found['b1'] = tensor
        print(f"  [OK] Bias Camada 1 encontrado: {shape}")
    elif name == 'sequential/dense_2/MatMul':
        tensors_found['w2'] = tensor
        print(f"  [OK] Pesos Camada 2 encontrados: {shape}")
    elif name == 'sequential/dense_2/BiasAdd/ReadVariableOp':
        tensors_found['b2'] = tensor
        print(f"  [OK] Bias Camada 2 encontrado: {shape}")
    elif name == 'sequential/output/MatMul':
        tensors_found['w_out'] = tensor
        print(f"  [OK] Pesos de Saida encontrados: {shape}")
    elif name == 'sequential/output/BiasAdd/ReadVariableOp':
        tensors_found['b_out'] = tensor
        print(f"  [OK] Bias de Saida encontrado: {shape}")

# Gerar o código C
print("\nGerando arquivo C...")
c_code = """#ifndef MODEL_WEIGHTS_H
#define MODEL_WEIGHTS_H

#include <stdint.h>

// ============================================================
// PESOS E BIASES EXTRAIDOS AUTOMATICAMENTE DO MODELO INT8
// Formato C: [out_features][in_features] (já nativo do TFLite neste modelo)
// ============================================================

"""

# Camada 1
if 'w1' in tensors_found and 'b1' in tensors_found:
    w1 = tensors_found['w1']
    b1 = tensors_found['b1']
    out_dim, in_dim = w1.shape
    c_code += f"// Camada 1: Dense(187 -> 32)\n"
    c_code += f"int8_t weights_layer1[{out_dim}][{in_dim}] = {{\n"
    for row in w1:
        c_code += "    {" + ", ".join([str(int(x)) for x in row]) + "},\n"
    c_code += "};\n\n"
    
    c_code += f"int32_t bias_layer1[{b1.shape[0]}] = {{" + ", ".join([str(int(x)) for x in b1]) + "};\n\n"

# Camada 2
if 'w2' in tensors_found and 'b2' in tensors_found:
    w2 = tensors_found['w2']
    b2 = tensors_found['b2']
    out_dim, in_dim = w2.shape
    c_code += f"// Camada 2: Dense(32 -> 16)\n"
    c_code += f"int8_t weights_layer2[{out_dim}][{in_dim}] = {{\n"
    for row in w2:
        c_code += "    {" + ", ".join([str(int(x)) for x in row]) + "},\n"
    c_code += "};\n\n"
    
    c_code += f"int32_t bias_layer2[{b2.shape[0]}] = {{" + ", ".join([str(int(x)) for x in b2]) + "};\n\n"

# Camada de Saída
if 'w_out' in tensors_found and 'b_out' in tensors_found:
    w_out = tensors_found['w_out']
    b_out = tensors_found['b_out']
    out_dim, in_dim = w_out.shape
    c_code += f"// Camada de Saida: Dense(16 -> 1)\n"
    c_code += f"int8_t weights_output[{out_dim}][{in_dim}] = {{\n"
    for row in w_out:
        c_code += "    {" + ", ".join([str(int(x)) for x in row]) + "},\n"
    c_code += "};\n\n"
    
    c_code += f"int32_t bias_output[{b_out.shape[0]}] = {{" + ", ".join([str(int(x)) for x in b_out]) + "};\n\n"

c_code += "#endif // MODEL_WEIGHTS_H\n"

with open(output_path, 'w') as f:
    f.write(c_code)

print(f"Sucesso! Arquivo gerado em: {output_path}")
print("Verifique o arquivo para confirmar que as matrizes estão preenchidas.")