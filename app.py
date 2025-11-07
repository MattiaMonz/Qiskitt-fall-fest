#!/usr/bin/env python
# -*- coding: utf-8 -*-

import streamlit as st
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import threading
import time
import io
import contextlib
from random import choice, randint, random, sample

# --- Importazioni Qiskit (come da tuo script) ---
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, depolarizing_error

# =============================================================================
# COPIA-INCOLLA DI TUTTA LA LOGICA DEL TUO SCRIPT (con modifiche minime)
# =============================================================================

# NOTA: Ho rimosso i 'print' da alcune funzioni per un log più pulito
# e li ho messi in 'run_simulation'.

def alice(q_channel, c_channel, key_len=10):
    """
    Alice's side of the protocol.
    """
    print(f"[Alice] Starting. Generating {key_len} bits and bases.")

    # 1. Generate bits and bases
    alice_bits = [randint(0, 1) for _ in range(key_len)]
    alice_bases = [choice(["Z", "X"]) for _ in range(key_len)]

    # 2. Create and "send" qubits
    q_channel.clear()
    for i in range(key_len):
        qc = QuantumCircuit(1, 1)
        if alice_bits[i] == 1:
            qc.x(0)
        if alice_bases[i] == "X":
            qc.h(0)
        q_channel.append(qc)

    print(f"[Alice] Sent {len(q_channel)} qubits on the quantum channel.")

    # 3. Wait for Bob's bases
    print("[Alice] Waiting for Bob to publish his bases on the classical channel...")
    while "bob_bases" not in c_channel:
        time.sleep(0.01) # Sleep più breve per streamlit

    bob_bases = c_channel["bob_bases"]
    print("[Alice] Received Bob's bases.")

    # 4. Publish her bases
    c_channel["alice_bases"] = alice_bases

    # 5. Sift her key
    sifted_alice_key = []
    for i in range(key_len):
        if alice_bases[i] == bob_bases[i]:
            sifted_alice_key.append(alice_bits[i])

    print(f"[Alice] Sifted key: {''.join(map(str, sifted_alice_key))}")
    return alice_bits, sifted_alice_key


# --- QISKIT NOISE ---
def create_hardware_noise_model(prob_depolarizing):
    """
    Crea un semplice modello di rumore hardware (rumore depolarizzante).
    """
    if prob_depolarizing == 0:
        print("[Noise] Creating Ideal Hardware model (Noise=0.0%).")
        return None  # Nessun rumore

    error_1 = depolarizing_error(prob_depolarizing, 1)
    noise_model = NoiseModel()
    noise_model.add_quantum_error(error_1, ["x", "h"], [0])

    print(
        f"[Noise] Created hardware noise model with {prob_depolarizing * 100:.2f}% depolarizing error on X and H gates."
    )
    return noise_model


def bob(q_channel, c_channel, key_len=10, eve_intercept_prob=0.0, noise_model=None):
    """
    Bob's side of the protocol.
    """
    print(f"[Bob] Starting. (Eve Intercept Prob: {eve_intercept_prob * 100:.0f}%)")

    simulator = AerSimulator(noise_model=noise_model)

    # 1. Simulate Eve/Noise (attacco 'intercept-and-resend')
    if eve_intercept_prob > 0:
        print("[Bob/Eve] Eavesdropper is intercepting the quantum channel...")
        intercept_info = []
        circuits_for_eve = []

        for i in range(key_len):
            if random() < eve_intercept_prob:  # Eve intercetta
                eve_basis = choice(["Z", "X"])
                intercept_info.append({"index": i, "basis": eve_basis})
                qc_from_alice = q_channel[i].copy()
                if eve_basis == "X":
                    qc_from_alice.h(0)
                qc_from_alice.measure(0, 0)
                circuits_for_eve.append(qc_from_alice)

        if circuits_for_eve:
            print(
                f"[Bob/Eve] Eve is measuring {len(circuits_for_eve)} qubits..."
            )
            transpiled_eve = transpile(circuits_for_eve, simulator)
            result_eve = simulator.run(transpiled_eve, shots=1, memory=True).result()
            measured_bits = [
                int(result_eve.get_memory(k)[0]) for k in range(len(circuits_for_eve))
            ]

            for k, info in enumerate(intercept_info):
                original_index = info["index"]
                eve_basis = info["basis"]
                eve_measured_bit = measured_bits[k]
                qc_for_bob = QuantumCircuit(1, 1)
                if eve_measured_bit == 1:
                    qc_for_bob.x(0)
                if eve_basis == "X":
                    qc_for_bob.h(0)
                q_channel[original_index] = qc_for_bob

    # 2. Generate Bob's bases
    print(f"[Bob] Receiving {len(q_channel)} qubits...")
    bob_bases = [choice(["Z", "X"]) for _ in range(key_len)]

    # 3. Measure qubits
    circuits_to_run = []
    for i in range(key_len):
        qc = q_channel[i]
        if bob_bases[i] == "X":
            qc.h(0)
        qc.measure(0, 0)
        circuits_to_run.append(qc)

    transpiled_circuits = transpile(circuits_to_run, simulator)
    result = simulator.run(transpiled_circuits, shots=1, memory=True).result()

    bob_results = []
    for i in range(len(circuits_to_run)):
        bob_results.append(int(result.get_memory(i)[0]))

    print(f"[Bob] Measured results: {''.join(map(str, bob_results))}")

    # 4. Publish Bob' bases
    c_channel["bob_bases"] = bob_bases
    print("[Bob] Published his bases on the classical channel.")

    # 5. Wait for Alice's bases
    print("[Bob] Waiting for Alice to publish her bases...")
    while "alice_bases" not in c_channel:
        time.sleep(0.01) # Sleep più breve

    alice_bases = c_channel["alice_bases"]
    print("[Bob] Received Alice's bases.")

    # 6. Sift his key
    sifted_bob_key = []
    for i in range(key_len):
        if bob_bases[i] == alice_bases[i]:
            sifted_bob_key.append(bob_results[i])

    print(f"[Bob] Sifted key: {''.join(map(str, sifted_bob_key))}")
    return bob_results, sifted_bob_key


def estimate_qber(sifted_alice, sifted_bob, sample_size=0.5):
    """
    Stima il QBER e rimuove i bit di test.
    (Senza print, per un log più pulito)
    """
    if not sifted_alice or not sifted_bob:
        return 0.0, [], []

    num_samples = int(len(sifted_alice) * sample_size)
    if num_samples == 0:
        return 0.0, sifted_alice, sifted_bob # Chiave troppo corta

    sample_indices = sample(range(len(sifted_alice)), num_samples)
    sample_indices.sort(reverse=True)

    errors = 0
    final_alice = list(sifted_alice)
    final_bob = list(sifted_bob)

    for i in sample_indices:
        alice_sample_bit = final_alice.pop(i)
        bob_sample_bit = final_bob.pop(i)
        if alice_sample_bit != bob_sample_bit:
            errors += 1

    qber = errors / num_samples
    return qber, final_alice, final_bob, num_samples


def run_simulation(key_len, eve_intercept_prob, noise_model):
    """
    Esegue una singola simulazione e RITORNA un dizionario di risultati.
    (Questa funzione è stata modificata per Streamlit)
    """
    q_channel = []
    c_channel = {}
    results = {}

    alice_thread = threading.Thread(
        target=lambda: results.update({"alice": alice(q_channel, c_channel, key_len)})
    )
    bob_thread = threading.Thread(
        target=lambda: results.update(
            {"bob": bob(q_channel, c_channel, key_len, eve_intercept_prob, noise_model)}
        )
    )

    alice_thread.start()
    time.sleep(0.01)
    bob_thread.start()
    alice_thread.join()
    bob_thread.join()

    if "alice" not in results or "bob" not in results:
        print("[Error] A thread failed. Aborting.")
        return {'qber': -1, 'initial_len': key_len, 'sifted_len': 0, 'final_len': 0}

    _, sifted_alice_key = results["alice"]
    _, sifted_bob_key = results["bob"]

    print("\n--- Sifting Complete ---")
    print(f"Alice Sifted Key ({len(sifted_alice_key)}): {''.join(map(str, sifted_alice_key))}")
    print(f"Bob Sifted Key   ({len(sifted_bob_key)}): {''.join(map(str, sifted_bob_key))}")

    qber, final_alice, final_bob, num_samples = estimate_qber(sifted_alice_key, sifted_bob_key)

    print("\n--- Final Analysis ---")
    print(f"Initial Key Length:   {key_len}")
    print(f"Sifted Key Length:    {len(sifted_alice_key)}")
    print(f"Test Sample Size:     {num_samples}")
    print(f"Final Key Length:     {len(final_alice)}")
    print(f"Quantum Bit Error Rate (QBER): {qber:.2%}")

    SECURITY_THRESHOLD = 0.15 # Soglia del tuo script
    security_status = ""
    if qber > SECURITY_THRESHOLD:
        security_status = f"RILEVATO! (QBER {qber:.2%} > {SECURITY_THRESHOLD:.0%})"
        final_len = 0
    else:
        security_status = f"SICURO (QBER {qber:.2%} <= {SECURITY_THRESHOLD:.0%})"
        final_len = len(final_alice)
        print(f">> Final Shared Key:   {''.join(map(str, final_alice))}")
        print(f">> Keys Match:         {final_alice == final_bob}")
    
    # Ritorna un dizionario ricco per Streamlit
    return {
        'qber': qber,
        'initial_len': key_len,
        'sifted_len': len(sifted_alice_key),
        'final_len': final_len,
        'basis_match_count': len(sifted_alice_key),
        'basis_mismatch_count': key_len - len(sifted_alice_key),
        'security_status': security_status
    }


# =============================================================================
# --- INTERFACCIA STREAMLIT ---
# =============================================================================

st.set_page_config(layout="wide")
st.title("🛰️ Simulatore Avanzato Quantum Key Distribution (BB84)")
st.markdown("Basato su simulazione Qiskit con threading e modelli di rumore.")

# --- 1. CONTROLLI UTENTE NELLA SIDEBAR ---
st.sidebar.header("Parametri di Simulazione")

key_len_input = st.sidebar.slider(
    "Numero di Qubit (N)", 
    min_value=50, 
    max_value=2000, 
    value=200, 
    step=50,
    help="Quanti qubit invia Alice. Valori più alti sono più lenti ma più accurati."
)

eve_prob_input = st.sidebar.slider(
    "Probabilità Intercetto Eve", 
    min_value=0.0, 
    max_value=1.0, 
    value=0.0, 
    step=0.05,
    help="La probabilità (0.0 a 1.0) che Eve intercetti un singolo qubit."
)

# QUA LA NOVITA': Slider per il rumore hardware
hardware_noise_input = st.sidebar.slider(
    "Rumore Hardware (Depolarizing)", 
    min_value=0.0, 
    max_value=0.1, # 10% è un rumore molto alto
    value=0.0, 
    step=0.005,
    format="%.3f",
    help="Probabilità di errore depolarizzante su gate X e H. Simula un hardware imperfetto."
)

st.sidebar.markdown("---")
run_button = st.sidebar.button("Esegui Simulazione Singola")
st.sidebar.markdown("---")
analysis_button = st.sidebar.button("Genera Grafico Analisi QBER vs. Rumore")


# --- 2. ESECUZIONE SIMULAZIONE SINGOLA ---
if run_button:
    st.header("Risultati Simulazione Singola")
    
    # 1. Creiamo il modello di rumore dai parametri
    with st.spinner("Creazione modello di rumore..."):
        noise_model = create_hardware_noise_model(hardware_noise_input)

    # 2. Eseguiamo la simulazione catturando i log
    log_stream = io.StringIO()
    with st.spinner(f"Esecuzione simulazione con {key_len_input} qubits... (potrebbe richiedere tempo)"):
        with contextlib.redirect_stdout(log_stream):
            results = run_simulation(key_len_input, eve_prob_input, noise_model)

    # 3. Mostriamo i risultati
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Metriche Chiave")
        st.metric("QBER (Quantum Bit Error Rate)", f"{results['qber']:.2%}")
        
        if "RILEVATO" in results['security_status']:
            st.error(f"⚠️ {results['security_status']}")
        else:
            st.success(f"✅ {results['security_status']}")

        st.subheader("Lunghezze Chiavi (Sifting)")
        key_data = {
            'Fase': ['1. Iniziale (N)', '2. Sifted (Basi Uguali)', '3. Finale (Sicura)'],
            'Lunghezza': [results['initial_len'], results['sifted_len'], results['final_len']]
        }
        key_df = pd.DataFrame(key_data).set_index('Fase')
        st.bar_chart(key_df)

    with col2:
        st.subheader("Confronto Basi (Alice vs Bob)")
        try:
            basis_data = {'Match': results['basis_match_count'], 'Mismatch': results['basis_mismatch_count']}
            fig, ax = plt.subplots()
            ax.pie(basis_data.values(), labels=basis_data.keys(), autopct='%1.1f%%',
                   colors=['#4CAF50', '#FFC107'])
            ax.set_title("Percentuale Corrispondenza Basi")
            st.pyplot(fig)
        except ZeroDivisionError:
            st.error("Nessun bit scambiato, impossibile generare grafico.")

    # 4. Mostriamo i log
    with st.expander("Mostra Log di Simulazione Completo"):
        st.code(log_stream.getvalue())


# --- 3. ESECUZIONE ANALISI (GRAFICO) ---
if analysis_button:
    st.header("Analisi: QBER vs. Intercetto Eve (con Rumore Hardware)")
    st.markdown(f"""
    Questo grafico replica lo **Scenario 4** del tuo script.
    - Confronta un hardware **Ideale (0% rumore)** con un hardware **Rumoroso ({hardware_noise_input*100:.1f}% rumore)**.
    - Fa variare la probabilità di intercetto di Eve sull'asse X.
    - Esegue {key_len_input} qubit per punto, con una media di 3 run per punto.
    """)

    with st.spinner(f"Esecuzione di {15 * 2 * 3} simulazioni... Questo richiederà diversi minuti!"):
        # L'asse X è la probabilità di intercettazione di Eve
        eve_prob_levels = np.linspace(0, 1, 15)  # 15 punti per il grafico
        avg_qbers_ideal_hw = []
        avg_qbers_noisy_hw = []
        
        # Creiamo i modelli di rumore UNA SOLA VOLTA
        noise_model_none = create_hardware_noise_model(0.0)
        noise_model_realistic = create_hardware_noise_model(hardware_noise_input)

        progress_bar = st.progress(0)
        status_text = st.empty()
        
        # Catturiamo i log anche qui
        log_stream_analysis = io.StringIO()
        with contextlib.redirect_stdout(log_stream_analysis):
            
            # Eseguiamo la simulazione per entrambi i modelli di hardware
            for i, eve_prob in enumerate(eve_prob_levels):
                status_text.text(f"Simulando Eve Intercept Prob: {eve_prob:.2f}...")
                
                # 1. Esegui con hardware IDEALE
                print(f"\n[Analysis] Simulating Eve={eve_prob:.2f}, Noise=0.0%")
                qbers_ideal = []
                for _ in range(3):  # Media su 3 run per velocità
                    # La funzione ritorna un dizionario, prendiamo il QBER con la sua chiave
                    results_dict = run_simulation( 
                        key_len=key_len_input,
                        eve_intercept_prob=eve_prob,
                        noise_model=noise_model_none,
                    )
                    qbers_ideal.append(results_dict['qber'])
                avg_qbers_ideal_hw.append(np.mean(qbers_ideal))

                # 2. Esegui con hardware RUMOROSO
                print(f"\n[Analysis] Simulating Eve={eve_prob:.2f}, Noise={hardware_noise_input*100:.1f}%")
                qbers_noisy = []
                for _ in range(3):  # Media su 3 run per velocità
                    # Stessa modifica qui
                    results_dict = run_simulation(
                        key_len=key_len_input,
                        eve_intercept_prob=eve_prob,
                        noise_model=noise_model_realistic,
                    )
                    qbers_noisy.append(results_dict['qber'])
                avg_qbers_noisy_hw.append(np.mean(qbers_noisy))
                
                progress_bar.progress((i + 1) / len(eve_prob_levels))

        status_text.success("Simulazione completata! Generazione grafico...")

        # Plotting (codice identico al tuo)
        plt.figure(figsize=(10, 7))
        
        # Linea 1: Hardware Ideale
        plt.plot(
            eve_prob_levels,
            avg_qbers_ideal_hw,
            "bo-",
            label="Simulated QBER (Ideal Hardware, 0% Noise)",
        )
        
        # Linea 2: Hardware Rumoroso
        plt.plot(
            eve_prob_levels,
            avg_qbers_noisy_hw,
            "go-",
            label=f"Simulated QBER ({hardware_noise_input * 100:.1f}% Hardware Noise)",
        )
        
        # Linea 3: Limite teorico (solo Eve)
        plt.plot(
            eve_prob_levels,
            eve_prob_levels * 0.25,
            "r--",
            label="Theoretical QBER (Eve-only, 0.25 * P(Eve))",
        )

        plt.title("BB84: QBER vs. Eve Interception (with Hardware Noise)")
        plt.xlabel("Eve Interception Probability (eve_intercept_prob)")
        plt.ylabel("Quantum Bit Error Rate (QBER)")
        plt.legend()
        plt.grid(True)
        plt.ylim(bottom=0)
        
        st.pyplot(plt.gcf())
        
        st.markdown("""
        ### Come leggere questo grafico:
        * **Linea Rossa Tratteggiata (Teorica):** Mostra il QBER *teorico* causato solo da Eve (QBER = Prob_Eve * 0.25).
        * **Linea Blu (Ideale):** Dovrebbe seguire la linea teorica. Parte da QBER=0, perché senza Eve e senza rumore hardware, non ci sono errori.
        * **Linea Verde (Rumoroso):** Questa linea parte da un QBER **maggiore di zero** (anche con Eve=0%). Questo è il "rumore di fondo" introdotto dall'hardware. Il QBER totale è una combinazione del rumore di Eve e del rumore dell'hardware.
        """)
        
        with st.expander("Mostra Log di Analisi Completo"):
            st.code(log_stream_analysis.getvalue())