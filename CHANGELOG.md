# Mudanças

## 2.2.1

Correções de uma revisão geral do servidor e do painel.

Desligamento e estado:

- Um agendamento feito com `--dry-run` não é mais retomado pelo shutlite de verdade (que desligaria o PC). A simulação usa um arquivo de estado próprio.
- Fechar a janela no X com um desligamento pendente agora entrega o que falta ao Windows, como o Ctrl+C e o `--stop` já faziam.
- Se a entrega falha ao parar com `--stop`, o shutlite não tenta de novo escondido depois de avisar que o desligamento não vai acontecer.
- "Agendar às 23:30" não desliga mais às 23:29:59, nem aparece como 23:29 no painel.
- As mensagens de parada dizem "reinício" quando o agendamento é de reinício.

Configuração e inicialização:

- Um `config.json` com erro de digitação não é mais substituído por um novo: o shutlite aponta a linha do erro e não mexe no arquivo.
- Abrir o `shutlite.exe` com ele já rodando abre o painel em vez de mostrar erro de porta em uso.
- Com `--bind`, os endereços e o QR code mostram só o que responde de verdade.
- Mensagens claras para `--port 0`, PIN sem aspas, pasta de dados sem permissão e falha no início automático.
- Um pedido com JSON malformado recebe resposta de erro em vez de ter a conexão derrubada.

Painel:

- Um link de pareamento malformado não derruba mais a página.
- A queda do Wi-Fi aparece em até uns 10 segundos; antes o painel podia seguir mostrando a contagem como garantida.
- "Reinício agendado" não cobre mais o botão de tema em celulares.
- No computador, os avisos não tapam mais o botão Cancelar. Com o celular deitado, o Cancelar cabe na tela.
- Enter nos campos de minutos, horário e PIN aciona o botão ao lado, e o foco do teclado não se perde depois de uma ação.
- Se o PIN mudar com o painel aberto no PC, ele se atualiza sozinho.
- O aviso de agendamento que sumiu diz que ele pode ter sido cancelado em outro aparelho.

## 2.2.0

Primeira versão com executável: baixe o `shutlite-2.2.0.exe` e dê dois cliques, sem instalar o Python.

**Novidades**

- `shutlite.exe`: abre o painel no navegador ao iniciar e mostra os endereços numa janela. Fechar a janela para o shutlite.
- `--autostart on` no `.exe` inicia o shutlite minimizado junto com o Windows.
- Modo silencioso: o shutlite conta o tempo sozinho e só chama o Windows no último minuto, sem o aviso de desligamento a cada toque no painel.
- Interface e identidade visual novas, com tema claro e escuro.
- `--check` diz se o servidor está rodando; `--open` abre o painel no navegador.

**Correções**

- Parar o shutlite enquanto um comando ao Windows estava em andamento podia dizer que o desligamento "NÃO vai acontecer" quando ele ia acontecer. Agora o aviso diz que ele pode acontecer e como impedir.
- Reagendar substitui o agendamento anterior em vez de falhar em silêncio.
- O agendamento sobrevive a um reinício do shutlite, e saltos de relógio ou suspensão descartam a contagem em vez de desligar fora de hora.

**Segurança**

- PIN aleatório de 6 dígitos na primeira execução, com trava após erros seguidos.
- Só aceita clientes da rede local e recusa pedidos vindos de outros sites.

**Aviso**

O `.exe` não tem assinatura digital. Na primeira vez o Windows mostra "O Windows protegeu o computador": clique em **Mais informações** e depois em **Executar assim mesmo**. Os SHA-256 dos arquivos estão em `SHA256SUMS.txt`.

## 2.1.0

Primeira versão publicada no GitHub: servidor em Python puro e painel web para desligar ou reiniciar o PC pela rede local.
