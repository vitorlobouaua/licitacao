# Licitações LF (app para Windows)

1. Digite o CNPJ e clique em **Consultar CNPJ**: o app lê os CNAEs na Receita e marca os tipos de serviço.
2. Ajuste os tipos de serviço, os estados e, se quiser, as cidades (botão "Usar cidades do Sertão").
3. Em "Tipo de licitação", marque as modalidades (pregão, dispensa, concorrência, credenciamento etc.) e se quer só registro de preços (Ata).
4. Clique em **Buscar licitações abertas**. Uma varredura de um estado leva cerca de 30 minutos (o PNCP é lento).
5. Dois cliques numa linha abrem o edital no PNCP. "Exportar Excel" salva a lista.
6. Ao fechar a janela, o app fica no ícone perto do relógio e procura licitações novas a cada X horas,
   com notificação do Windows. Marque "Iniciar com o Windows" para ele ligar sozinho.

Dados ficam em %APPDATA%\LicitacoesLF\dados.db.

Para gerar o .exe: dê dois cliques em `construir_exe.bat` (precisa do Python instalado).
Arquivos: `app.py` (janela), `nucleo.py` (CNPJ, PNCP, histórico), `cnaes.py` (CNAE -> palavras-chave).
