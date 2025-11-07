# File: bb84_engine.py

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit_aer import Aer
from qiskit.visualization import plot_histogram

# 1. Definiamo il simulatore
# Useremo 'aer_simulator' che è veloce e potente
simulator = Aer.get_backend('aer_simulator')

def run_bb84_simulation(n_qubits, eve_noise_prob):
    """
    Esegue una simulazione completa del protocollo BB84.

    Parametri:
    - n_qubits (int): Numero totale di qubit da inviare (lunghezza chiave iniziale).
    - eve_noise_prob (float): Probabilità (0.0 a 1.0) che Eve intercetti 
                              e misuri un qubit, introducendo rumore.

    Ritorna:
    - results (dict): Un dizionario contenente tutte le metriche della simulazione.
    """
    
    # --- PASSO 1: Preparazione di Alice ---
    # Alice genera N bit casuali (la sua chiave)
    alice_bits = np.random.randint(2, size=n_qubits)
    
    # Alice genera N basi casuali (0 per Z-basis, 1 per X-basis)
    alice_bases = np.random.randint(2, size=n_qubits)

    # --- PASSO 2: Preparazione di Bob ---
    # Bob genera N basi di misurazione casuali
    bob_bases = np.random.randint(2, size=n_qubits)
    
    # --- PASSO 3: Creazione dei Circuiti Quantistici (Alice + Eve + Bob) ---
    circuits = []
    for i in range(n_qubits):
        qc = QuantumCircuit(1, 1) # 1 qubit, 1 bit classico
        
        # Codifica di Alice
        if alice_bits[i] == 1:
            qc.x(0)  # Se il bit è 1, applica X (flip)
        if alice_bases[i] == 1:
            qc.h(0)  # Se la base è X, applica Hadamard
        
        qc.barrier()
        
        # Simulazione di EVE (Eavesdropping)
        # Con probabilità 'eve_noise_prob', Eve misura e re-invia
        if np.random.rand() < eve_noise_prob:
            # Eve sceglie una base a caso (0=Z, 1=X)
            eve_basis = np.random.randint(2)
            if eve_basis == 1:
                qc.h(0) # Eve misura in base X
            
            # La misurazione di Eve collassa lo stato
            qc.measure(0, 0) 
            
            # Eve re-invia il qubit *basandosi sulla sua misura*
            # Questo è simulato implicitamente resettando e 
            # ri-preparando, ma per semplicità aggiungiamo un 
            # errore potenziale. Il modo più semplice per simularlo
            # è far sì che la sua misurazione disturbi lo stato
            # prima che arrivi a Bob.
            
            # Dopo la misura di Eve, lo stato è collassato. 
            # Se la base di Eve era diversa da quella di Alice, 
            # lo stato inviato a Bob sarà ora casuale.
            # (Per semplicità, la misura stessa introduce il disturbo)
            
            # Ri-prepariamo (questo non è perfetto, ma simula il disturbo)
            # Se la base di Eve era 1 (X), dobbiamo rimettere H per 
            # tornare alla base Z prima della misurazione di Bob
            if eve_basis == 1:
                qc.h(0)
        
        qc.barrier()

        # Misurazione di Bob
        if bob_bases[i] == 1:
            qc.h(0)  # Se Bob misura in base X, applica Hadamard
        
        qc.measure(0, 0) # Bob misura
        circuits.append(qc)
        
    # --- PASSO 4: Esecuzione della Simulazione ---
    # Transpiliamo i circuiti per il simulatore
    t_circuits = transpile(circuits, simulator)
    
    # Eseguiamo tutti gli N circuiti, ognuno con 1 solo "shot"
    job = simulator.run(t_circuits, shots=1)
    results = job.result()
    
    # Estraiamo i bit misurati da Bob
    # get_counts() per 1 shot darà {'0': 1} o {'1': 1}
    bob_bits = []
    for i in range(n_qubits):
        counts = results.get_counts(i)
        measured_bit = int(list(counts.keys())[0])
        bob_bits.append(measured_bit)

    # --- PASSO 5: Sifting (Setacciatura) ---
    # Alice e Bob confrontano pubblicamente le loro basi
    
    sifted_indices = [] # Indici dove le basi coincidono
    basis_match_count = 0
    
    for i in range(n_qubits):
        if alice_bases[i] == bob_bases[i]:
            sifted_indices.append(i)
            basis_match_count += 1
            
    sifted_len = len(sifted_indices)
    
    # Se non ci sono bit setacciati, non possiamo continuare
    if sifted_len == 0:
        return {
            'qber': 0,
            'initial_len': n_qubits,
            'sifted_len': 0,
            'final_len': 0,
            'basis_match_count': 0,
            'basis_mismatch_count': n_qubits,
            'security_status': "FALLITO (No basis match)"
        }

    # Creiamo le chiavi setacciate
    alice_sifted_key = [alice_bits[i] for i in sifted_indices]
    bob_sifted_key = [bob_bits[i] for i in sifted_indices]
    
    # --- PASSO 6: Stima del QBER (Quantum Bit Error Rate) ---
    # Alice e Bob confrontano un SOTTOINSIEME della loro chiave setacciata
    # per calcolare il tasso di errore e rilevare Eve.
    
    # Scegliamo circa 50% dei bit setacciati per il test
    test_size = sifted_len // 2
    if test_size == 0 and sifted_len > 0:
         test_size = 1 # Testiamo almeno un bit se ne abbiamo
        
    test_indices = np.random.choice(range(sifted_len), size=test_size, replace=False)
    
    mismatches = 0
    for i in test_indices:
        if alice_sifted_key[i] != bob_sifted_key[i]:
            mismatches += 1
            
    qber = mismatches / test_size
    
    # --- PASSO 7: Generazione Chiave Finale ---
    
    # La chiave finale è composta dai bit setacciati *non* usati per il test
    final_key_len = sifted_len - test_size
    
    # Decisione di sicurezza
    SECURITY_THRESHOLD = 0.11 # Soglia teorica comune
    if qber > SECURITY_THRESHOLD:
        security_status = f"RILEVATO EVE! (QBER {qber:.2%} > {SECURITY_THRESHOLD:.0%})"
        final_key_len = 0 # La chiave viene scartata!
    else:
        security_status = f"SICURO (QBER {qber:.2%} <= {SECURITY_THRESHOLD:.0%})"
        
    # --- PASSO 8: Ritorno dei Risultati ---
    return {
        'qber': qber,
        'initial_len': n_qubits,
        'sifted_len': sifted_len,
        'final_len': final_key_len,
        'basis_match_count': basis_match_count,
        'basis_mismatch_count': n_qubits - basis_match_count,
        'security_status': security_status
    }


# --- Blocco di Test ---
# Questo codice viene eseguito SOLO se lanci questo file direttamente
# (es. `python bb84_engine.py`)
# È utilissimo per il debugging!
if __name__ == "__main__":
    
    print("--- Test Esecuzione BB84 (Senza Eve) ---")
    results_no_eve = run_bb84_simulation(n_qubits=1000, eve_noise_prob=0.0)
    print(results_no_eve)
    
    print("\n--- Test Esecuzione BB84 (Con Eve) ---")
    results_with_eve = run_bb84_simulation(n_qubits=1000, eve_noise_prob=0.5)
    print(results_with_eve)