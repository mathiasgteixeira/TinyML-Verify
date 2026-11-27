import tensorflow as tf
import numpy as np

print("=== Diagnóstico do Modelo TFLite ===")
model_path = 'modelo_cardiaco_int8.tflite'

try:
    interpreter = tf.lite.Interpreter(model_path=model_path)
    interpreter.allocate_tensors()
    
    print(f"\nEncontrados {len(interpreter.get_tensor_details())} tensores no modelo:\n")
    
    for detail in interpreter.get_tensor_details():
        name = detail['name']
        shape = detail['shape']
        dtype = detail['dtype']
        
        # Mapeamento de tipos NumPy para nomes legíveis
        dtype_names = {
            np.int8: "INT8",
            np.int32: "INT32",
            np.int64: "INT64",
            np.float32: "FLOAT32"
        }
        dtype_str = dtype_names.get(dtype, str(dtype))
        
        print(f"Nome: {name}")
        print(f"  Shape: {shape}")
        print(f"  Tipo : {dtype_str}")
        print("-" * 50)
        
except Exception as e:
    print(f"Erro ao carregar o modelo: {e}")