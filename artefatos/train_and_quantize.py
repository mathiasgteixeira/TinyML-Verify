import numpy as np
import tensorflow as tf
import os

print("=== Treinamento e Quantização TinyML-Verify ===\n")

# 1. Carregar os dados
print("Carregando dataset...")
X_train = np.load('dataset/X_train.npy')
y_train = np.load('dataset/y_train.npy')
X_test = np.load('dataset/X_test.npy')
y_test = np.load('dataset/y_test.npy')

# Adicionar dimensão de canal (necessário para o TensorFlow)
# Shape final: (amostras, 187, 1)
X_train = np.expand_dims(X_train, axis=-1)
X_test = np.expand_dims(X_test, axis=-1)

print(f"Shapes: X_train={X_train.shape}, X_test={X_test.shape}")

# 2. Definir a Arquitetura da Rede (MLP Simplificada para Viabilidade do ESBMC)
print("\nConstruindo modelo MLP...")
model = tf.keras.Sequential([
    tf.keras.layers.Input(shape=(187, 1)),
    tf.keras.layers.Flatten(),
    
    # Camada oculta 1: 32 neurônios (mantida pequena para verificação formal)
    tf.keras.layers.Dense(32, activation='relu', name='dense_1'),
    
    # Camada oculta 2: 16 neurônios
    tf.keras.layers.Dense(16, activation='relu', name='dense_2'),
    
    # Camada de saída: 1 neurônio com sigmoid (0 = Normal, 1 = Arritmia)
    tf.keras.layers.Dense(1, activation='sigmoid', name='output')
])

model.compile(
    optimizer=tf.keras.optimizers.Adam(learning_rate=0.001),
    loss='binary_crossentropy',
    metrics=['accuracy']
)

# 3. Treinar o Modelo
print("\nIniciando treinamento (30 épocas)...")
history = model.fit(
    X_train, y_train,
    epochs=30,
    batch_size=32,
    validation_split=0.2,
    verbose=1
)

# 4. Avaliar no conjunto de teste
print("\nAvaliando no conjunto de teste...")
test_loss, test_acc = model.evaluate(X_test, y_test, verbose=0)
print(f"Acurácia no teste (Float32): {test_acc:.4f} ({test_acc*100:.2f}%)")

# 5. Salvar modelo Float32
model.save('modelo_cardiaco_float32.h5')
print("Modelo Float32 salvo como 'modelo_cardiaco_float32.h5'")

# 6. Quantização Post-Training (PTQ) para INT8
print("\nIniciando quantização INT8 via TFLite...")

# Função geradora para o dataset de calibração (o TFLite precisa de dados float32 aqui)
def representative_dataset():
    # Usamos 100 amostras aleatórias do treino para calibrar as escalas
    for i in range(100):
        yield [X_train[i:i+1].astype(np.float32)]

converter = tf.lite.TFLiteConverter.from_keras_model(model)
converter.optimizations = [tf.lite.Optimize.DEFAULT]
converter.representative_dataset = representative_dataset

# Forçar operações e tensores de entrada/saída em INT8
converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
converter.inference_input_type = tf.int8
converter.inference_output_type = tf.int8

tflite_quant_model = converter.convert()

# 7. Salvar e comparar tamanhos
with open('modelo_cardiaco_int8.tflite', 'wb') as f:
    f.write(tflite_quant_model)

size_float = os.path.getsize('modelo_cardiaco_float32.h5') / 1024
size_int8 = len(tflite_quant_model) / 1024

print(f"Modelo INT8 salvo como 'modelo_cardiaco_int8.tflite'")
print(f"Tamanho Float32: {size_float:.2f} KB")
print(f"Tamanho INT8:    {size_int8:.2f} KB")
print(f"Redução de tamanho: {((size_float - size_int8) / size_float) * 100:.1f}%")
print("\nPipeline de Treinamento e Quantização concluído com sucesso!")