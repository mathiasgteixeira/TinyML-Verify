import wfdb
import numpy as np
import os
from sklearn.utils import shuffle

print("=== Processando MIT-BIH para TinyML-Verify ===")

# Lista dos registros disponíveis na sua pasta x_mitdb
records = [
    '108', '109', '111', '112', '113', '114', '115', '116', '117', '121',
    '122', '123', '124', '220', '221', '222', '223', '228', '230', '231',
    '232', '233', '234'
]

WINDOW_SIZE = 187  # Tamanho padrão da janela de batimento
HALF_WINDOW = WINDOW_SIZE // 2
NORMAL_BEATS = ['N', 'L', 'R', 'e', 'j']

X_data = []
y_data = []

print(f"Processando {len(records)} registros...")

for record_name in records:
    try:
        # Caminho com prefixo x_ (ex: x_mitdb/x_108)
        file_path = os.path.join('x_mitdb', f'x_{record_name}')

        # O wfdb procura o .dat e o .hea automaticamente para ler o sinal bruto
        record = wfdb.rdrecord(file_path) 

        # O wfdb procura o .atr para ler as anotações dos médicos N: batimentos normais V: arritmia cardíaca
        annotation = wfdb.rdann(file_path, 'atr') 

        # Aqui extraímos o valor de tensão dos batimentos do coração
        signal = record.p_signal[:, 0] 
        
        # Aqui extraímos as letras (N, V, L, etc.)
        annotations = annotation.symbol
        sample_indices = annotation.sample
        
        print(f"Processando {record_name}... ({len(annotations)} batimentos)")
        
        for idx, symbol in zip(sample_indices, annotations):
            if idx - HALF_WINDOW >= 0 and idx + (WINDOW_SIZE - HALF_WINDOW) <= len(signal):
                window = signal[idx - HALF_WINDOW : idx + (WINDOW_SIZE - HALF_WINDOW)]
                
                # 0 = Normal, 1 = Arritmia
                label = 0 if symbol in NORMAL_BEATS else 1
                
                X_data.append(window)
                y_data.append(label)
                
    except Exception as e:
        print(f"Aviso: Erro ao ler {record_name}. Erro: {e}")

X = np.array(X_data)
y = np.array(y_data)

print(f"\nTotal de batimentos extraídos: {len(X)}")
print(f"Distribuição bruta: Normal={np.sum(y==0)}, Arritmia={np.sum(y==1)}")

# Balanceamento e Limitação
print("\nBalanceando e limitando dataset...")
idx_normal = np.where(y == 0)[0]
idx_arrhythmia = np.where(y == 1)[0]

# Limitar a 1500 amostras de cada classe
MAX_SAMPLES = 1500
idx_n_sel = np.random.choice(idx_normal, min(len(idx_normal), MAX_SAMPLES), replace=False)
idx_a_sel = np.random.choice(idx_arrhythmia, min(len(idx_arrhythmia), MAX_SAMPLES), replace=False)

selected_indices = np.concatenate([idx_n_sel, idx_a_sel])
X_balanced, y_balanced = shuffle(X[selected_indices], y[selected_indices], random_state=42)

# Divisão 80/20
split_idx = int(len(X_balanced) * 0.8)
X_train, y_train = X_balanced[:split_idx], y_balanced[:split_idx]
X_test, y_test = X_balanced[split_idx:], y_balanced[split_idx:]

print(f"Treino: {X_train.shape} | Teste: {X_test.shape}")

# Salvar
os.makedirs('dataset', exist_ok=True)
np.save('dataset/X_train.npy', X_train)
np.save('dataset/y_train.npy', y_train)
np.save('dataset/X_test.npy', X_test)
np.save('dataset/y_test.npy', y_test)

print("\nArquivos .npy salvos na pasta 'dataset/'.")