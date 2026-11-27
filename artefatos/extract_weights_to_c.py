import tensorflow as tf
import numpy as np
import os

print("=== Extraindo pesos do .tflite para C Header ===")

model_path = 'modelo_cardiaco_int8.tflite'
output_dir = 'verificacao'
os.makedirs(output_dir, exist_ok=True)
output_path = os.path.join(output_dir, 'model_weights.h')

# Carregar o modelo quantizado
interpreter = tf.lite.Interpreter(model_path=model_path)
interpreter.allocate_tensors()

tensor_details = interpreter.get_tensor_details()

c_code = """#ifndef MODEL_WEIGHTS_H
#define MODEL_WEIGHTS_H

#include <stdint.h>

// ============================================================
// PESOS E BIASES EXTRAÍDOS AUTOMATICAMENTE DO MODELO INT8
// Atenção: Os pesos foram transpostos para o formato C [out][in]
// ============================================================
"""

weights_and_biases = []

for detail in tensor_details:
    name_lower = detail['name'].lower()
    shape = detail['shape']
    dtype = detail['dtype']
    tensor_index = detail['index']
    
    # Filtrar Pesos (Geralmente têm 'kernel' ou 'weight' no nome, são 2D e INT8)
    if ('kernel' in name_lower or 'weight' in name_lower) and len(shape) == 2 and dtype == np.int8:
        try:
            tensor = interpreter.get_tensor(tensor_index)
            # TFLite armazena como [in_features, out_features]. 
            # C precisa de [out_features, in_features] para o loop padrão.
            tensor_c = np.transpose(tensor)
            weights_and_biases.append({'type': 'weight', 'data': tensor_c, 'name': detail['name']})
        except ValueError as e:
            print(f"Aviso: Nao foi possivel ler o tensor '{detail['name']}'. Erro: {e}")
            
    # Filtrar Biases (Têm 'bias' no nome, são 1D e INT32)
    elif 'bias' in name_lower and len(shape) == 1 and dtype == np.int32:
        try:
            tensor = interpreter.get_tensor(tensor_index)
            weights_and_biases.append({'type': 'bias', 'data': tensor, 'name': detail['name']})
        except ValueError as e:
            print(f"Aviso: Não foi possível ler o bias '{detail['name']}'. Erro: {e}")

# Gerar o código C
layer_idx = 1
for item in weights_and_biases:
    if item['type'] == 'weight':
        out_dim, in_dim = item['data'].shape
        c_code += f"\n// Pesos da Camada {layer_idx} (Dense): [{out_dim}][{in_dim}]\n"
        c_code += f"int8_t weights_layer{layer_idx}[{out_dim}][{in_dim}] = {{\n"
        for row in item['data']:
            # Formata os números para caberem na linha
            row_str = ", ".join([str(int(x)) for x in row])
            c_code += f"    {{{row_str}}},\n"
        c_code += "};\n"
        
    elif item['type'] == 'bias':
        out_dim = item['data'].shape[0]
        bias_str = ", ".join([str(int(x)) for x in item['data']])
        c_code += f"\n// Bias da Camada {layer_idx}: [{out_dim}]\n"
        c_code += f"int32_t bias_layer{layer_idx}[{out_dim}] = {{{bias_str}}};\n"
        layer_idx += 1 # Só incrementa a camada após processar o bias

c_code += "\n#endif // MODEL_WEIGHTS_H\n"

# Salvar o arquivo
with open(output_path, 'w') as f:
    f.write(c_code)

print(f"\nSucesso! Arquivo gerado em: {output_path}")
print(f"Total de tensores extraídos com sucesso: {len(weights_and_biases)}")