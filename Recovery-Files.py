import os
import struct
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# Assinaturas com cabeçalho e rodapé fixos: (cabeçalho, rodapé, extensão, tamanho_max)
ASSINATURAS_FIXAS = {
    "JPG": (b"\xff\xd8\xff", b"\xff\xd9", ".jpg", 15 * 1024 * 1024),
    "PNG": (b"\x89PNG\r\n\x1a\n", b"IEND\xaeB\x60\x82", ".png", 15 * 1024 * 1024),
    "PDF": (b"%PDF-", b"%%EOF", ".pdf", 25 * 1024 * 1024),
}

# Tipos suportados na interface
TODOS_TIPOS = ["JPG", "PNG", "PDF", "MP3", "MP4"]

# Blocos válidos de um arquivo MP4 (ISO Base Media)
ATOMS_MP4_VALIDOS = {
    b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide",
    b"pnot", b"udta", b"meta", b"moof", b"mfra", b"uuid",
}

TAMANHO_BLOCO = 4 * 1024 * 1024  # Lê 4 MB por vez (melhor para vídeos/áudios)
MAX_MP4_BYTES = 150 * 1024 * 1024  # Limite de 150 MB por vídeo
MAX_MP3_BYTES = 15 * 1024 * 1024   # Limite de 15 MB por música


class RecuperadorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Recuperador de Arquivos (JPG, PNG, PDF, MP3, MP4)")
        self.root.geometry("640x480")
        self.root.resizable(False, False)

        self.parar_evento = threading.Event()
        self.em_execucao = False

        self._construir_interface()

    def _construir_interface(self):
        pad = {"padx": 12, "pady": 6}

        # Frame de Origem
        frame_origem = ttk.LabelFrame(self.root, text="1. Origem (Disco, Pendrive, Cartão SD ou Imagem .img/.dd)")
        frame_origem.pack(fill="x", **pad)

        self.entry_origem = ttk.Entry(frame_origem)
        self.entry_origem.pack(side="left", fill="x", expand=True, padx=8, pady=8)
        self.entry_origem.insert(0, r"\\.\E:" if os.name == "nt" else "/dev/sdb1")

        ttk.Button(frame_origem, text="Arquivo .img", command=self._selecionar_imagem).pack(side="right", padx=8)

        # Frame de Destino
        frame_destino = ttk.LabelFrame(self.root, text="2. Pasta de Destino (USE OUTRO DISCO!)")
        frame_destino.pack(fill="x", **pad)

        self.entry_destino = ttk.Entry(frame_destino)
        self.entry_destino.pack(side="left", fill="x", expand=True, padx=8, pady=8)

        ttk.Button(frame_destino, text="Escolher Pasta", command=self._selecionar_destino).pack(side="right", padx=8)

        # Frame de Tipos de Arquivo
        frame_tipos = ttk.LabelFrame(self.root, text="3. Tipos de Arquivo para Recuperar")
        frame_tipos.pack(fill="x", **pad)

        self.vars_tipos = {}
        for tipo in TODOS_TIPOS:
            var = tk.BooleanVar(value=True)
            self.vars_tipos[tipo] = var
            ttk.Checkbutton(frame_tipos, text=tipo, variable=var).pack(side="left", padx=15, pady=6)

        # Botões de Controle
        frame_botoes = ttk.Frame(self.root)
        frame_botoes.pack(fill="x", **pad)

        self.btn_iniciar = ttk.Button(frame_botoes, text="Iniciar Varredura", command=self._iniciar_scan)
        self.btn_iniciar.pack(side="left", expand=True, fill="x", padx=(0, 5))

        self.btn_parar = ttk.Button(frame_botoes, text="Parar", command=self._parar_scan, state="disabled")
        self.btn_parar.pack(side="right", expand=True, fill="x", padx=(5, 0))

        # Barra de Progresso e Status
        self.progresso = ttk.Progressbar(self.root, mode="indeterminate")
        self.progresso.pack(fill="x", padx=12, pady=(4, 2))

        self.lbl_status = ttk.Label(self.root, text="Pronto. Execute como Administrador/root para ler discos físicos.")
        self.lbl_status.pack(anchor="w", padx=12, pady=(0, 6))

        # Área de Log
        self.txt_log = tk.Text(self.root, height=11, state="disabled", bg="#1e1e1e", fg="#d4d4d4", font=("Consolas", 9))
        self.txt_log.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _selecionar_imagem(self):
        caminho = filedialog.askopenfilename(
            title="Selecione uma imagem de disco",
            filetypes=[("Imagens de Disco", "*.img *.dd *.raw *.bin"), ("Todos os arquivos", "*.*")],
        )
        if caminho:
            self.entry_origem.delete(0, tk.END)
            self.entry_origem.insert(0, caminho)

    def _selecionar_destino(self):
        pasta = filedialog.askdirectory(title="Selecione a pasta para salvar os arquivos recuperados")
        if pasta:
            self.entry_destino.delete(0, tk.END)
            self.entry_destino.insert(0, pasta)

    def _log(self, mensagem: str):
        self.root.after(0, self._inserir_log, mensagem)

    def _inserir_log(self, mensagem: str):
        self.txt_log.config(state="normal")
        self.txt_log.insert(tk.END, mensagem + "\n")
        self.txt_log.see(tk.END)
        self.txt_log.config(state="disabled")

    def _atualizar_status(self, texto: str):
        self.root.after(0, lambda: self.lbl_status.config(text=texto))

    def _iniciar_scan(self):
        origem = self.entry_origem.get().strip()
        destino = self.entry_destino.get().strip()
        tipos_selecionados = [t for t, v in self.vars_tipos.items() if v.get()]

        if not origem or not destino:
            messagebox.showwarning("Campos obrigatórios", "Informe a origem e a pasta de destino.")
            return
        if not tipos_selecionados:
            messagebox.showwarning("Seleção vazia", "Selecione pelo menos um tipo de arquivo.")
            return

        os.makedirs(destino, exist_ok=True)
        self.parar_evento.clear()
        self.em_execucao = True
        self.btn_iniciar.config(state="disabled")
        self.btn_parar.config(state="normal")
        self.progresso.start(10)

        thread = threading.Thread(
            target=self._executar_carving,
            args=(origem, destino, tipos_selecionados),
            daemon=True,
        )
        thread.start()

    def _parar_scan(self):
        if self.em_execucao:
            self.parar_evento.set()
            self._log("[!] Solicitando interrupção da varredura...")

    def _extrair_mp4(self, disco, offset_ftyp: int, destino: str, indice: int) -> int:
        """Lê os atoms sequenciais do MP4 a partir do offset inicial e salva o vídeo."""
        pos_atual = disco.tell()
        offset_inicio = offset_ftyp - 4
        if offset_inicio < 0:
            return 0

        tamanho_total = 0
        try:
            disco.seek(offset_inicio)
            while tamanho_total < MAX_MP4_BYTES:
                cabecalho_atom = disco.read(8)
                if len(cabecalho_atom) < 8:
                    break

                tam_atom, tipo_atom = struct.unpack(">I4s", cabecalho_atom)

                if tipo_atom not in ATOMS_MP4_VALIDOS:
                    break

                if tam_atom == 1:  # Tamanho estendido de 64 bits
                    ext = disco.read(8)
                    if len(ext) < 8:
                        break
                    tam_atom = struct.unpack(">Q", ext)[0]
                    if tam_atom < 16:
                        break
                    disco.seek(tam_atom - 16, os.SEEK_CUR)
                elif tam_atom >= 8:
                    disco.seek(tam_atom - 8, os.SEEK_CUR)
                else:
                    break

                tamanho_total += tam_atom

            # Salva se tiver pelo menos 10 KB
            if 10240 <= tamanho_total <= MAX_MP4_BYTES:
                disco.seek(offset_inicio)
                nome_arq = f"recuperado_{indice:04d}.mp4"
                caminho_arq = os.path.join(destino, nome_arq)

                restante = tamanho_total
                with open(caminho_arq, "wb") as out:
                    while restante > 0:
                        chunk = disco.read(min(1024 * 1024, restante))
                        if not chunk:
                            break
                        out.write(chunk)
                        restante -= len(chunk)

                self._log(f"[+] Encontrado: {nome_arq} ({tamanho_total / (1024 * 1024):.2f} MB)")
                return tamanho_total
        except Exception:
            pass
        finally:
            disco.seek(pos_atual)

        return 0

    def _extrair_mp3(self, disco, offset_id3: int, destino: str, indice: int) -> int:
        """Extrai arquivo MP3 a partir de um cabeçalho ID3v2 válido."""
        pos_atual = disco.tell()
        try:
            disco.seek(offset_id3)
            cabecalho = disco.read(10)
            if len(cabecalho) < 10 or not cabecalho.startswith(b"ID3"):
                return 0

            # Versão ID3v2 (major <= 4) e flags válidas
            if cabecalho[3] > 4 or cabecalho[4] != 0:
                return 0

            # Calcula tamanho da tag ID3v2 (synchsafe integer)
            tam_tag = (
                ((cabecalho[6] & 0x7F) << 21)
                | ((cabecalho[7] & 0x7F) << 14)
                | ((cabecalho[8] & 0x7F) << 7)
                | (cabecalho[9] & 0x7F)
            )

            # Pula a tag ID3v2 e verifica se há um quadro MPEG logo depois (sync 0xFF 0xE0+)
            disco.seek(offset_id3 + 10 + tam_tag)
            sync = disco.read(2)
            if len(sync) < 2 or sync[0] != 0xFF or (sync[1] & 0xE0) != 0xE0:
                return 0

            # Extrai até encontrar bloco grande de zeros ou atingir o limite
            disco.seek(offset_id3)
            dados_mp3 = bytearray()
            zeros_seguidos = b"\x00" * 4096

            while len(dados_mp3) < MAX_MP3_BYTES:
                chunk = disco.read(65536)
                if not chunk:
                    break
                pos_zero = chunk.find(zeros_seguidos)
                if pos_zero != -1 and len(dados_mp3) > 10 + tam_tag + 16384:
                    dados_mp3.extend(chunk[:pos_zero])
                    break
                dados_mp3.extend(chunk)

            if len(dados_mp3) >= 32768:  # Mínimo 32 KB para evitar falsos positivos
                nome_arq = f"recuperado_{indice:04d}.mp3"
                caminho_arq = os.path.join(destino, nome_arq)
                with open(caminho_arq, "wb") as out:
                    out.write(dados_mp3)
                self._log(f"[+] Encontrado: {nome_arq} ({len(dados_mp3) / (1024 * 1024):.2f} MB)")
                return len(dados_mp3)
        except Exception:
            pass
        finally:
            disco.seek(pos_atual)

        return 0

    def _executar_carving(self, origem: str, destino: str, tipos: list[str]):
        recuperados = 0
        bytes_lidos = 0
        buffer = b""
        sobreposicao = 64

        self._log(f"[*] Iniciando varredura em: {origem}")
        self._log(f"[*] Salvando em: {destino}")

        try:
            with open(origem, "rb") as disco:
                while not self.parar_evento.is_set():
                    offset_bloco = disco.tell()
                    bloco = disco.read(TAMANHO_BLOCO)
                    if not bloco:
                        break

                    bytes_lidos += len(bloco)
                    dados = buffer + bloco
                    offset_base_dados = offset_bloco - len(buffer)

                    # 1. Tipos com cabeçalho e rodapé fixos (JPG, PNG, PDF)
                    for tipo in tipos:
                        if tipo not in ASSINATURAS_FIXAS:
                            continue
                        cabecalho, rodape, extensao, tam_max = ASSINATURAS_FIXAS[tipo]
                        inicio = 0

                        while not self.parar_evento.is_set():
                            pos_inicio = dados.find(cabecalho, inicio)
                            if pos_inicio == -1:
                                break

                            pos_fim = dados.find(rodape, pos_inicio + len(cabecalho))
                            if pos_fim != -1:
                                fim_real = pos_fim + len(rodape)
                                tamanho = fim_real - pos_inicio

                                if 1024 <= tamanho <= tam_max:
                                    recuperados += 1
                                    nome_arq = f"recuperado_{recuperados:04d}{extensao}"
                                    caminho_arq = os.path.join(destino, nome_arq)

                                    with open(caminho_arq, "wb") as out:
                                        out.write(dados[pos_inicio:fim_real])

                                    self._log(f"[+] Encontrado: {nome_arq} ({tamanho / 1024:.1f} KB)")

                                inicio = fim_real
                            else:
                                break

                    # 2. Recuperação de MP4 (via atoms)
                    if "MP4" in tipos:
                        inicio = 0
                        while not self.parar_evento.is_set():
                            pos = dados.find(b"ftyp", inicio)
                            if pos == -1:
                                break
                            offset_abs = offset_base_dados + pos
                            tam = self._extrair_mp4(disco, offset_abs, destino, recuperados + 1)
                            if tam > 0:
                                recuperados += 1
                            inicio = pos + 4

                    # 3. Recuperação de MP3 (via cabeçalho ID3v2)
                    if "MP3" in tipos:
                        inicio = 0
                        while not self.parar_evento.is_set():
                            pos = dados.find(b"ID3", inicio)
                            if pos == -1:
                                break
                            offset_abs = offset_base_dados + pos
                            tam = self._extrair_mp3(disco, offset_abs, destino, recuperados + 1)
                            if tam > 0:
                                recuperados += 1
                            inicio = pos + 3

                    buffer = dados[-sobreposicao:] if len(dados) > sobreposicao else dados
                    mb_lidos = bytes_lidos / (1024 * 1024)
                    self._atualizar_status(f"Lidos: {mb_lidos:.1f} MB | Arquivos recuperados: {recuperados}")

            self._log(f"[*] Varredura concluída! Total recuperado: {recuperados} arquivo(s).")
            self._atualizar_status(f"Concluído! {recuperados} arquivo(s) recuperado(s).")

        except PermissionError:
            self._log("[ERRO] Permissão negada. Execute como Administrador (Windows) ou sudo (Linux/macOS).")
            self._atualizar_status("Erro de permissão.")
        except FileNotFoundError:
            self._log(f"[ERRO] Origem não encontrada: {origem}")
            self._atualizar_status("Origem não encontrada.")
        except Exception as e:
            self._log(f"[ERRO] {e}")
            self._atualizar_status("Erro durante a varredura.")
        finally:
            self.em_execucao = False
            self.root.after(0, self._finalizar_ui)

    def _finalizar_ui(self):
        self.progresso.stop()
        self.btn_iniciar.config(state="normal")
        self.btn_parar.config(state="disabled")


if __name__ == "__main__":
    root = tk.Tk()
    app = RecuperadorApp(root)
    root.mainloop()
