"""Licitações LF: busca licitações pelo CNPJ e avisa quando surgem novas.

Janela (tkinter) + ícone perto do relógio (pystray) + notificações do Windows.
Rodar:  python app.py           (abre a janela)
        python app.py --bandeja (inicia minimizado, usado ao ligar o Windows)
"""
import os, queue, sys, threading, webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime, timedelta

import nucleo
from cnaes import GRUPOS, grupos_do_cnae, palavras_para_cnaes

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:  # o app funciona sem bandeja, só não minimiza para lá
    pystray = None

NOME = "Licitações LF"
SERTAO = ["Curaçá", "Uauá", "Paulo Afonso", "Jeremoabo", "Canudos", "Juazeiro", "Antas",
          "Coronel João Sá", "Cícero Dantas", "Fátima", "Adustina", "Paripiranga", "Heliópolis",
          "Ribeira do Pombal", "Tucano", "Euclides da Cunha", "Monte Santo", "Cansanção"]


def icone_img():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, 62, 62), 12, fill=(31, 78, 120))
    d.ellipse((14, 12, 42, 40), outline="white", width=6)
    d.line((37, 35, 52, 52), fill="white", width=7)
    return img


class App:
    def __init__(self, iniciar_oculto=False):
        self.banco = nucleo.Banco()
        self.fila = queue.Queue()
        self.parar_flag = threading.Event()
        self.evento_agora = threading.Event()
        self.ocupado = False
        self.empresa = self.banco.get("empresa")

        self.root = tk.Tk()
        self.root.title(NOME)
        self.root.geometry("1240x820")
        self.root.protocol("WM_DELETE_WINDOW", self.fechar_janela)
        self._montar()
        self._carregar_config()
        self.atualizar_tabela()

        self.icone = None
        if pystray:
            menu = pystray.Menu(pystray.MenuItem("Abrir", lambda: self.fila.put(("mostrar",)), default=True),
                                pystray.MenuItem("Procurar novas agora", lambda: self.fila.put(("monitor_agora",))),
                                pystray.MenuItem("Sair", lambda: self.fila.put(("sair",))))
            self.icone = pystray.Icon("licitacoes_lf", icone_img(), NOME, menu)
            self.icone.run_detached()
        if iniciar_oculto and self.icone:
            self.root.withdraw()

        self.root.after(200, self._processar_fila)
        threading.Thread(target=self._loop_monitor, daemon=True).start()

    # ------------------------------------------------------------ interface
    def _montar(self):
        st = ttk.Style()
        st.configure("Treeview", rowheight=24)
        topo = ttk.Frame(self.root, padding=8)
        topo.pack(fill="x")

        # Empresa
        fe = ttk.LabelFrame(topo, text="1. Empresa", padding=8)
        fe.pack(side="left", fill="both", expand=True)
        linha = ttk.Frame(fe); linha.pack(fill="x")
        ttk.Label(linha, text="CNPJ:").pack(side="left")
        self.var_cnpj = tk.StringVar()
        ent = ttk.Entry(linha, textvariable=self.var_cnpj, width=22)
        ent.pack(side="left", padx=4)
        ent.bind("<Return>", lambda e: self.consultar_cnpj())
        ttk.Button(linha, text="Consultar CNPJ", command=self.consultar_cnpj).pack(side="left")
        self.lbl_empresa = ttk.Label(fe, text="Digite o CNPJ e clique em Consultar.", wraplength=420)
        self.lbl_empresa.pack(fill="x", pady=4)
        self.lst_cnae = tk.Listbox(fe, height=6)
        self.lst_cnae.pack(fill="both", expand=True)

        # O que buscar
        fg = ttk.LabelFrame(topo, text="2. O que buscar", padding=8)
        fg.pack(side="left", fill="both", padx=8)
        self.vars_grupo = {}
        for i, g in enumerate(GRUPOS):
            v = tk.BooleanVar()
            ttk.Checkbutton(fg, text=g, variable=v).grid(row=i % 6, column=i // 6, sticky="w", padx=2)
            self.vars_grupo[g] = v
        ttk.Label(fg, text="Palavras extras (separe por vírgula):").grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.var_extras = tk.StringVar()
        ttk.Entry(fg, textvariable=self.var_extras, width=48).grid(row=7, column=0, columnspan=2, sticky="we")

        # Onde
        fo = ttk.LabelFrame(topo, text="3. Onde", padding=8)
        fo.pack(side="left", fill="both")
        ttk.Label(fo, text="Estados:").grid(row=0, column=0, sticky="w")
        self.lst_uf = tk.Listbox(fo, selectmode="multiple", height=7, width=6, exportselection=False)
        for u in nucleo.UFS:
            self.lst_uf.insert("end", u)
        self.lst_uf.grid(row=1, column=0, rowspan=4, sticky="ns")
        ttk.Label(fo, text="Cidades (opcional, separe por vírgula):").grid(row=0, column=1, sticky="w", padx=6)
        self.txt_cidades = tk.Text(fo, width=34, height=4, wrap="word")
        self.txt_cidades.grid(row=1, column=1, padx=6, sticky="we")
        ttk.Button(fo, text="Usar cidades do Sertão", command=self._cidades_sertao).grid(row=2, column=1, sticky="w", padx=6)
        ttk.Button(fo, text="Limpar cidades", command=lambda: self.txt_cidades.delete("1.0", "end")).grid(row=3, column=1, sticky="w", padx=6)

        # Tipo de licitação
        fm = ttk.LabelFrame(self.root, text="4. Tipo de licitação (Lei 14.133)", padding=(8, 4))
        fm.pack(fill="x", padx=8, pady=(0, 6))
        self.vars_mod = {}
        for i, (cod, nome) in enumerate(nucleo.MODALIDADES.items()):
            v = tk.BooleanVar(value=cod in nucleo.MODALIDADES_PADRAO)
            ttk.Checkbutton(fm, text=nome, variable=v).grid(row=i // 7, column=i % 7, sticky="w", padx=4)
            self.vars_mod[cod] = v
        ttk.Label(fm, text="Registro de preços (Ata):").grid(row=2, column=0, sticky="w", padx=4, pady=(4, 0))
        self.var_srp = tk.StringVar(value="todos")
        for j, (val, txt) in enumerate((("todos", "Todas"), ("so_srp", "Só registro de preços / Ata"), ("sem_srp", "Sem registro de preços"))):
            ttk.Radiobutton(fm, text=txt, value=val, variable=self.var_srp).grid(row=2, column=1 + j, sticky="w", padx=4, pady=(4, 0))
        ttk.Label(fm, text="Tomada de preços e convite foram extintos pela Lei 14.133 e não existem no PNCP.",
                  foreground="#777777").grid(row=2, column=4, columnspan=3, sticky="w", padx=4, pady=(4, 0))

        # Ações
        fa = ttk.Frame(self.root, padding=(8, 0))
        fa.pack(fill="x")
        self.btn_buscar = ttk.Button(fa, text="Buscar licitações abertas", command=self.buscar_tudo)
        self.btn_buscar.pack(side="left")
        ttk.Button(fa, text="Parar", command=self.parar_flag.set).pack(side="left", padx=4)
        ttk.Button(fa, text="Exportar Excel", command=self.exportar).pack(side="left", padx=4)
        ttk.Button(fa, text="Marcar todas como vistas", command=self._marcar_lidas).pack(side="left", padx=4)
        self.var_monitor = tk.BooleanVar(value=True)
        self.var_horas = tk.IntVar(value=6)
        self.var_iniciar = tk.BooleanVar(value=False)
        ttk.Checkbutton(fa, text="Avisar novas a cada", variable=self.var_monitor, command=self._salvar_config).pack(side="left", padx=(20, 2))
        ttk.Spinbox(fa, from_=1, to=24, width=3, textvariable=self.var_horas, command=self._salvar_config).pack(side="left")
        ttk.Label(fa, text="horas").pack(side="left", padx=2)
        ttk.Checkbutton(fa, text="Iniciar com o Windows", variable=self.var_iniciar, command=self._iniciar_com_windows).pack(side="left", padx=12)

        # Tabela
        ft = ttk.Frame(self.root, padding=8)
        ft.pack(fill="both", expand=True)
        cols = ("nova", "prazo", "municipio", "orgao", "objeto", "valor", "grupo", "modalidade", "srp")
        self.tree = ttk.Treeview(ft, columns=cols, show="headings")
        for c, t, w in zip(cols, ("", "Prazo propostas", "Município/UF", "Órgão", "Objeto", "Valor (R$)", "Tipo", "Modalidade", "Ata/SRP"),
                           (40, 120, 140, 200, 400, 110, 160, 140, 60)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="e" if c == "valor" else "w")
        sb = ttk.Scrollbar(ft, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("nova", background="#FFF4CC")
        self.tree.bind("<Double-1>", self._abrir_edital)
        self.links = {}

        self.var_status = tk.StringVar(value="Pronto. Dê dois cliques numa licitação para abrir o edital.")
        ttk.Label(self.root, textvariable=self.var_status, relief="sunken", padding=4).pack(fill="x", side="bottom")

    def _cidades_sertao(self):
        self.txt_cidades.delete("1.0", "end")
        self.txt_cidades.insert("1.0", ", ".join(SERTAO))
        self.lst_uf.selection_set(nucleo.UFS.index("BA"))

    # ------------------------------------------------------------ config
    def _filtro(self):
        grupos = [g for g, v in self.vars_grupo.items() if v.get()]
        ufs = [nucleo.UFS[i] for i in self.lst_uf.curselection()]
        cidades = [c for c in self.txt_cidades.get("1.0", "end").replace("\n", ",").split(",") if c.strip()]
        extras = self.var_extras.get().split(",")
        mods = [c for c, v in self.vars_mod.items() if v.get()]
        return nucleo.Filtro(grupos, extras, ufs, cidades, nucleo.EXCLUIR_PADRAO, mods, self.var_srp.get())

    def _salvar_config(self):
        f = self._filtro()
        self.banco.set("filtro", dict(f.para_dict(), cidades_texto=self.txt_cidades.get("1.0", "end").strip()))
        try:
            h = int(self.var_horas.get())
        except Exception:
            h = 6
        self.banco.set("monitor", {"ativo": self.var_monitor.get(), "horas": h})

    def _carregar_config(self):
        f = self.banco.get("filtro")
        if f:
            for g in f.get("grupos", []):
                if g in self.vars_grupo:
                    self.vars_grupo[g].set(True)
            self.var_extras.set(", ".join(f.get("extras", [])))
            for u in f.get("ufs", []):
                if u in nucleo.UFS:
                    self.lst_uf.selection_set(nucleo.UFS.index(u))
            self.txt_cidades.insert("1.0", f.get("cidades_texto", ""))
            if f.get("modalidades"):
                for c, v in self.vars_mod.items():
                    v.set(c in f["modalidades"])
            self.var_srp.set(f.get("srp", "todos"))
        else:
            self.lst_uf.selection_set(nucleo.UFS.index("BA"))
        m = self.banco.get("monitor", {"ativo": True, "horas": 6})
        self.var_monitor.set(m["ativo"]); self.var_horas.set(m["horas"])
        self.var_iniciar.set(self._esta_no_iniciar())
        if self.empresa:
            self._mostrar_empresa(self.empresa, marcar=False)

    # ------------------------------------------------------------ CNPJ
    def consultar_cnpj(self):
        cnpj = self.var_cnpj.get()
        self.var_status.set("Consultando CNPJ na Receita...")
        def tarefa():
            try:
                self.fila.put(("empresa", nucleo.consultar_cnpj(cnpj)))
            except Exception as e:
                self.fila.put(("erro", f"Não foi possível consultar o CNPJ: {e}"))
        threading.Thread(target=tarefa, daemon=True).start()

    def _mostrar_empresa(self, emp, marcar=True):
        self.empresa = emp
        self.var_cnpj.set(emp["cnpj"])
        nome = emp["razao"] + (f" ({emp['fantasia']})" if emp.get("fantasia") else "")
        self.lbl_empresa.config(text=f"{nome}\n{emp.get('municipio', '')}/{emp.get('uf', '')} · {len(emp['cnaes'])} CNAEs")
        self.lst_cnae.delete(0, "end")
        for cod, desc in emp["cnaes"]:
            g = grupos_do_cnae(cod)
            marca = "✓" if g else "–"
            self.lst_cnae.insert("end", f"{marca} {nucleo.formatar_cnae(cod)}  {desc}")
            if not g:
                self.lst_cnae.itemconfig("end", foreground="#888888")
        if marcar:
            grupos, sem = palavras_para_cnaes([c for c, _ in emp["cnaes"]])
            for g, v in self.vars_grupo.items():
                v.set(g in grupos)
            if emp.get("uf") in nucleo.UFS and not self.lst_uf.curselection():
                self.lst_uf.selection_set(nucleo.UFS.index(emp["uf"]))
            self.banco.set("empresa", emp)
            self._salvar_config()
            msg = f"{len(grupos)} tipos de serviço marcados pelos CNAEs."
            if sem:
                msg += f" {len(sem)} CNAEs sem relação com licitações de engenharia (em cinza)."
            self.var_status.set(msg + " Ajuste se quiser e clique em Buscar.")

    # ------------------------------------------------------------ busca
    def buscar_tudo(self):
        if self.ocupado:
            return
        f = self._filtro()
        if not f.regex:
            messagebox.showwarning(NOME, "Marque pelo menos um tipo de serviço ou consulte um CNPJ.")
            return
        if not f.ufs:
            messagebox.showwarning(NOME, "Escolha pelo menos um estado.")
            return
        if not [c for c, v in self.vars_mod.items() if v.get()]:
            messagebox.showwarning(NOME, "Marque pelo menos um tipo de licitação.")
            return
        self._salvar_config()
        self.banco.limpar()
        self.atualizar_tabela()
        self.ocupado = True
        self.parar_flag.clear()
        self.btn_buscar.state(["disabled"])
        def tarefa():
            n = 0
            try:
                for it in nucleo.buscar_abertas(f, progresso=lambda s: self.fila.put(("status", f"Buscando: {s} · {n} encontradas")),
                                                parar=self.parar_flag.is_set):
                    if self.banco.salvar(it, nova=False):
                        n += 1
                        self.fila.put(("tabela",))
                self.banco.set("ultima_busca", datetime.now().isoformat())
                fim = "Busca interrompida" if self.parar_flag.is_set() else "Busca concluída"
                self.fila.put(("fim", f"{fim}: {n} licitações encontradas."))
            except Exception as e:
                self.fila.put(("fim", f"Erro na busca: {e}"))
        threading.Thread(target=tarefa, daemon=True).start()

    def _loop_monitor(self):
        """Procura licitações novas de tempos em tempos, em segundo plano."""
        while True:
            m = self.banco.get("monitor", {"ativo": True, "horas": 6})
            ultima = self.banco.get("ultima_busca")
            espera = m["horas"] * 3600
            if ultima:
                passou = (datetime.now() - datetime.fromisoformat(ultima)).total_seconds()
                espera = max(60, espera - passou)
            self.evento_agora.wait(espera if ultima else 3600)
            agora = self.evento_agora.is_set()
            self.evento_agora.clear()
            if not (m["ativo"] or agora) or self.ocupado:
                continue
            f_cfg = self.banco.get("filtro")
            if not f_cfg or not f_cfg.get("grupos") and not f_cfg.get("extras"):
                continue
            f = nucleo.Filtro(f_cfg["grupos"], f_cfg.get("extras", []), f_cfg["ufs"], f_cfg.get("cidades", []), nucleo.EXCLUIR_PADRAO,
                             f_cfg.get("modalidades"), f_cfg.get("srp", "todos"))
            desde = datetime.fromisoformat(ultima) - timedelta(days=1) if ultima else datetime.now() - timedelta(days=3)
            novas = []
            try:
                self.fila.put(("status", "Procurando licitações novas em segundo plano..."))
                for it in nucleo.buscar_novas(f, desde, progresso=lambda s: self.fila.put(("status", f"Monitorando: {s}"))):
                    if self.banco.salvar(it, nova=True):
                        novas.append(it)
                self.banco.set("ultima_busca", datetime.now().isoformat())
                self.fila.put(("novas", novas))
            except Exception as e:
                self.fila.put(("status", f"Monitoramento: falha de conexão ({e}). Tento de novo no próximo ciclo."))

    # ------------------------------------------------------------ eventos
    def _processar_fila(self):
        try:
            while True:
                ev = self.fila.get_nowait()
                tipo = ev[0]
                if tipo == "status":
                    self.var_status.set(ev[1])
                elif tipo == "empresa":
                    self._mostrar_empresa(ev[1])
                elif tipo == "erro":
                    self.var_status.set(ev[1]); messagebox.showerror(NOME, ev[1])
                elif tipo == "tabela":
                    self.atualizar_tabela()
                elif tipo == "fim":
                    self.ocupado = False
                    self.btn_buscar.state(["!disabled"])
                    self.atualizar_tabela()
                    self.var_status.set(ev[1])
                    self._notificar("Busca concluída", ev[1])
                elif tipo == "novas":
                    self.atualizar_tabela()
                    novas = ev[1]
                    hora = datetime.now().strftime("%H:%M")
                    if novas:
                        primeira = novas[0]
                        txt = f"{primeira['municipio']}/{primeira['uf']}: {primeira['objeto'][:120]}"
                        titulo = f"{len(novas)} licitação nova" if len(novas) == 1 else f"{len(novas)} licitações novas"
                        self._notificar(titulo, txt)
                        self.var_status.set(f"{titulo} às {hora} (destacadas em amarelo).")
                    else:
                        self.var_status.set(f"Nenhuma licitação nova na última verificação ({hora}).")
                elif tipo == "mostrar":
                    self.root.deiconify(); self.root.lift(); self.root.focus_force()
                elif tipo == "monitor_agora":
                    self.evento_agora.set()
                elif tipo == "sair":
                    self.sair()
                    return
        except queue.Empty:
            pass
        self.root.after(300, self._processar_fila)

    def _notificar(self, titulo, texto):
        if self.icone:
            try:
                self.icone.notify(texto, titulo)
            except Exception:
                pass

    def atualizar_tabela(self):
        self.tree.delete(*self.tree.get_children())
        self.links = {}
        for it in self.banco.todas():
            valor = f"{it['valor']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if it["valor"] else "-"
            iid = self.tree.insert("", "end", values=("NOVA" if it["nova"] else "", it["encerramento"], f"{it['municipio']}/{it['uf']}",
                                                       it["orgao"], it["objeto"], valor, it["grupo"], it["modalidade"], "Sim" if it.get("srp") else ""),
                                   tags=("nova",) if it["nova"] else ())
            self.links[iid] = it["link"]

    def _abrir_edital(self, _):
        sel = self.tree.selection()
        if sel:
            webbrowser.open(self.links[sel[0]])

    def _marcar_lidas(self):
        self.banco.marcar_lidas(); self.atualizar_tabela()

    def exportar(self):
        itens = self.banco.todas()
        if not itens:
            messagebox.showinfo(NOME, "Não há licitações para exportar."); return
        caminho = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                               initialfile=f"licitacoes_{datetime.now():%Y-%m-%d}.xlsx")
        if not caminho:
            return
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook(); ws = wb.active; ws.title = "Licitações"
        cab = ["Nova", "Prazo propostas", "Município", "UF", "Órgão", "Esfera", "Modalidade", "Tipo", "Ata/SRP", "Objeto", "Valor estimado (R$)", "Edital"]
        ws.append(cab)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F4E78")
        for it in itens:
            ws.append(["Sim" if it["nova"] else "", it["encerramento"], it["municipio"], it["uf"], it["orgao"], it["esfera"],
                       it["modalidade"], it["grupo"], "Sim" if it.get("srp") else "", it["objeto"], it["valor"] or None, f'=HYPERLINK("{it["link"]}","Abrir")'])
        for col, w in zip("ABCDEFGHIJKL", (6, 16, 20, 5, 34, 11, 20, 24, 8, 80, 16, 10)):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
        wb.save(caminho)
        self.var_status.set(f"Planilha salva em {caminho}")

    # ------------------------------------------------------------ Windows
    def _comando_iniciar(self):
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}" --bandeja'
        pyw = sys.executable.replace("python.exe", "pythonw.exe")
        return f'"{pyw}" "{os.path.abspath(__file__)}" --bandeja'

    def _esta_no_iniciar(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, "LicitacoesLF")
                return True
        except Exception:
            return False

    def _iniciar_com_windows(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
                if self.var_iniciar.get():
                    winreg.SetValueEx(k, "LicitacoesLF", 0, winreg.REG_SZ, self._comando_iniciar())
                else:
                    winreg.DeleteValue(k, "LicitacoesLF")
        except Exception as e:
            self.var_status.set(f"Não consegui alterar a inicialização automática: {e}")

    def fechar_janela(self):
        if self.icone:
            self.root.withdraw()
            self._notificar(NOME, "Continuo procurando licitações. Clique no ícone perto do relógio para abrir.")
        else:
            self.sair()

    def sair(self):
        self.parar_flag.set()
        if self.icone:
            self.icone.stop()
        self.root.destroy()

    def rodar(self):
        self.root.mainloop()


if __name__ == "__main__":
    App(iniciar_oculto="--bandeja" in sys.argv).rodar()
