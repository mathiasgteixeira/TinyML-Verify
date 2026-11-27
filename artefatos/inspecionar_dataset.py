import numpy as np
import os

print("=== Inspecionando Dataset TinyML-Verify ===\n")

# Caminho para a pasta onde os arquivos foram salvos
dataset_dir = 'dataset'

# Verifica se a pasta existe
if not os.path.exists(dataset_dir):
    print("ERRO: Pasta 'dataset' não encontrada. Execute o script de processamento primeiro.")
else:
    # 1. Carregar os arquivos .npy
    print("Carregando arquivos .npy...")
    X_train = np.load(os.path.join(dataset_dir, 'X_train.npy'))
    y_train = np.load(os.path.join(dataset_dir, 'y_train.npy'))
    X_test = np.load(os.path.join(dataset_dir, 'X_test.npy'))
    y_test = np.load(os.path.join(dataset_dir, 'y_test.npy'))

    # 2. Mostrar informações gerais (Shape e Tipo de Dado)
    print("\n--- Informações dos Arrays ---")
    print(f"X_train: Shape = {X_train.shape} | Tipo = {X_train.dtype}")
    print(f"y_train: Shape = {y_train.shape} | Tipo = {y_train.dtype}")
    print(f"X_test:  Shape = {X_test.shape}  | Tipo = {X_test.dtype}")
    print(f"y_test:  Shape = {y_test.shape}  | Tipo = {y_test.dtype}")

    # 3. Mostrar um exemplo prático dos dados
    print("\n--- Exemplo de Dados (Primeira Amostra de Treino) ---")
    print(f"Rótulo (Label) da primeira amostra: {y_train[0]} (0 = Normal, 1 = Arritmia)")
    
    print("\nPrimeiros 15 valores do sinal ECG (X_train[0]):")
    # Pega a primeira amostra e mostra apenas os primeiros 15 pontos para não poluir a tela
    print(np.array2string(X_train[0, :15], precision=4, suppress_small=True))
    
    print("\nInspeção concluída com sucesso! Os dados estão prontos para o TensorFlow.")