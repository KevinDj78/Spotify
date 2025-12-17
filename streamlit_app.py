import streamlit as st
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from spotipy.cache_handler import CacheHandler
import json
import time

# --- Configurazione Pagina ---
st.set_page_config(
    page_title="Spotify Playlist Collaborative Cleaner",
    page_icon="🎵",
    layout="centered"
)

st.title("🎵 Spotify Playlist Collaborative Cleaner")
st.markdown("""
Questa applicazione ti aiuta a pulire le playlist collaborative rimuovendo i brani aggiunti da utenti non autorizzati.
**Nessun dato viene salvato permanentemente.**
""")

# --- Gestione Autenticazione ---

class StreamlitSessionCacheHandler(CacheHandler):
    """
    Gestisce il token di Spotify direttamente in st.session_state per evitare
    di salvare file sensibili su disco in un ambiente cloud effimero.
    """
    def __init__(self, session_key="spotify_token_info"):
        self.session_key = session_key

    def get_cached_token(self):
        return st.session_state.get(self.session_key)

    def save_token_to_cache(self, token_info):
        st.session_state[self.session_key] = token_info

def get_auth_manager():
    """
    Inizializza e restituisce il gestore di autenticazione OAuth2.
    Legge le credenziali da st.secrets.
    """
    # Verifica presenza secrets
    if "SPOTIPY_CLIENT_ID" not in st.secrets:
        st.error("Errore: SPOTIPY_CLIENT_ID mancante in st.secrets.")
        st.stop()

    return SpotifyOAuth(
        client_id=st.secrets["SPOTIPY_CLIENT_ID"],
        client_secret=st.secrets["SPOTIPY_CLIENT_SECRET"],
        redirect_uri=st.secrets["SPOTIPY_REDIRECT_URI"],
        scope="playlist-read-collaborative playlist-modify-public playlist-modify-private",
        cache_handler=StreamlitSessionCacheHandler(),
        show_dialog=True
    )

# --- Logica Principale ---

# Inizializza auth manager
auth_manager = get_auth_manager()

# Gestione del flusso OAuth
# 1. Controlla se abbiamo un codice nei query params (ritorno dal login)
if "code" in st.query_params:
    code = st.query_params["code"]
    try:
        auth_manager.get_access_token(code)
        # Pulisci l'URL rimuovendo il codice
        st.query_params.clear()
        st.rerun()
    except Exception as e:
        st.error(f"Errore durante l'autenticazione: {e}")
        st.stop()

# 2. Controlla se abbiamo un token valido in cache (session_state)
if not auth_manager.validate_token(auth_manager.cache_handler.get_cached_token()):
    # Se non autenticato, mostra pulsante di login
    auth_url = auth_manager.get_authorize_url()
    st.info("Per iniziare, autenticati con il tuo account Spotify.")
    st.link_button("Login con Spotify", auth_url, type="primary")
else:
    # --- Utente Autenticato ---
    sp = spotipy.Spotify(auth_manager=auth_manager)
    user_info = sp.current_user()
    st.success(f"Autenticato come: **{user_info['display_name']}** ({user_info['id']})")

    st.divider()

    # --- Input Utente ---
    col1, col2 = st.columns(2)
    with col1:
        playlist_id = st.text_input("ID Playlist Spotify", help="Inserisci l'ID della playlist (lo trovi nell'URL della playlist)")
    with col2:
        allowed_users_input = st.text_area("User ID Autorizzati", help="Inserisci gli ID degli utenti autorizzati, separati da virgola")

    analyze_btn = st.button("Analizza Playlist", type="primary")

    # --- Logica di Analisi ---
    if analyze_btn and playlist_id and allowed_users_input:
        allowed_users = [u.strip() for u in allowed_users_input.split(",") if u.strip()]

        with st.spinner("Recupero brani della playlist..."):
            try:
                # Recupero tracce con paginazione
                tracks = []
                results = sp.playlist_items(playlist_id)
                tracks.extend(results['items'])
                while results['next']:
                    results = sp.next(results)
                    tracks.extend(results['items'])

                st.info(f"Trovati {len(tracks)} brani totali nella playlist.")

                # Identificazione Intrusi
                intruder_tracks = [] # Lista di brani da rimuovere
                backup_data = [] # Dati per il backup JSON

                for item in tracks:
                    track = item.get('track')
                    if not track: continue # Salta elementi vuoti o non-track

                    added_by = item.get('added_by', {}).get('id')
                    track_name = track.get('name')
                    track_uri = track.get('uri')

                    # Costruisci oggetto per backup
                    backup_entry = {
                        "name": track_name,
                        "uri": track_uri,
                        "added_by": added_by,
                        "added_at": item.get("added_at")
                    }
                    backup_data.append(backup_entry)

                    # Verifica se intruso
                    if added_by not in allowed_users:
                        intruder_tracks.append({
                            "uri": track_uri,
                            "name": track_name,
                            "added_by": added_by
                        })

                # Salva risultati in session_state per persistere dopo interazioni UI
                st.session_state["intruder_tracks"] = intruder_tracks
                st.session_state["backup_data"] = backup_data
                st.session_state["playlist_id_target"] = playlist_id

            except Exception as e:
                st.error(f"Errore durante l'analisi: {e}")

    # --- Risultati e Azioni ---
    if "intruder_tracks" in st.session_state:
        intruders = st.session_state["intruder_tracks"]
        backup = st.session_state.get("backup_data", [])
        target_playlist = st.session_state.get("playlist_id_target")

        st.divider()
        st.subheader("Risultati Analisi")

        # 1. Backup JSON (Obbligatorio prima di cancellare)
        st.write("### 1. Backup Dati")
        st.write("Scarica il backup della playlist corrente prima di procedere con la rimozione.")

        json_backup = json.dumps(backup, indent=4)
        st.download_button(
            label="Scarica Backup JSON",
            data=json_backup,
            file_name=f"backup_playlist_{target_playlist}.json",
            mime="application/json"
        )

        # 2. Riepilogo Intrusi
        st.write("### 2. Riepilogo Intrusi")
        if not intruders:
            st.success("Nessun brano di utenti non autorizzati trovato! La playlist è pulita.")
        else:
            st.warning(f"Trovati **{len(intruders)}** brani di utenti non autorizzati.")

            # Mostra dettaglio (primi 10 per non intasare la UI)
            with st.expander("Vedi dettagli brani intrusi"):
                for t in intruders:
                    st.write(f"- **{t['name']}** (aggiunto da: `{t['added_by']}`)")

            # 3. Rimozione (Batching)
            st.write("### 3. Pulizia")
            st.error("Attenzione: Questa azione è irreversibile (a meno che non ripristini manualmente dal backup).")

            if st.button("RIMUOVI BRANI ORA", type="primary"):
                uris_to_remove = [t["uri"] for t in intruders]

                # Logica di Batching (max 100 per richiesta)
                batch_size = 100
                progress_bar = st.progress(0)
                status_text = st.empty()

                try:
                    total_removed = 0
                    for i in range(0, len(uris_to_remove), batch_size):
                        batch = uris_to_remove[i:i + batch_size]

                        # playlist_remove_all_occurrences_of_items accetta una lista di URI
                        sp.playlist_remove_all_occurrences_of_items(target_playlist, batch)

                        total_removed += len(batch)
                        progress = min(total_removed / len(uris_to_remove), 1.0)
                        progress_bar.progress(progress)
                        status_text.text(f"Rimossi {total_removed}/{len(uris_to_remove)} brani...")
                        time.sleep(0.5) # Piccolo delay per non saturare l'API rate limit

                    st.success(f"Operazione completata! Rimossi {total_removed} brani.")

                    # Pulisci stato dopo successo
                    del st.session_state["intruder_tracks"]
                    st.balloons()

                except Exception as e:
                    st.error(f"Errore durante la rimozione: {e}")
