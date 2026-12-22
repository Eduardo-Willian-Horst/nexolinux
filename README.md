# NexoPlus

Painel de configurações para **Windows 11** e **Ubuntu** (antes chamado NexoLinux).

## Windows 11
```powershell
git clone https://github.com/Eduardo-Willian-Horst/NexoPlus.git
.\NexoPlus\windows\instalar.bat
```
Instala o Python e as dependências se faltarem e cria o atalho **NexoPlus** no menu Iniciar.
Para remover: `.\NexoPlus\windows\instalar.ps1 -Remover`.

Seções: informações do sistema (monitor ao vivo), aplicativos, atualizações (winget e Windows Update), drivers,
energia, inicialização automática, limpeza, espaço em disco, backup (pontos de restauração) e ajustes.

### Aprimoramento gráfico
Um botão instala e configura:
- barra superior ([YASB](https://github.com/amnweb/yasb));
- dock estilo macOS, Alt+Tab novo, menu Iniciar translúcido e barra sem miniaturas
  ([mods do Windhawk](https://windhawk.net/mods), dos respectivos autores, baixados do repositório oficial e conferidos por hash);
- fonte JetBrainsMono Nerd Font, tema escuro e barra de tarefas oculta.

“Voltar ao anterior” restaura o que havia antes. “Salvar o visual atual como perfil” guarda as suas mudanças
(e o papel de parede) em `%APPDATA%\NexoPlus\perfil`.

Também funciona pelo terminal, dentro de `windows`: `python -m nexoplus.visual plano|aplicar|reverter|exportar`.

## Ubuntu

Versão GTK4 + libadwaita, com visual nativo do GNOME.

### Seções
- **Atualizações**: apt, snap e flatpak pendentes e botão "Atualizar tudo".
- **Drivers**: drivers recomendados (ubuntu-drivers) com instalação confirmada.
- **Energia**: modo de desempenho, saúde da bateria, tempos de tela e suspensão.
- **Espaço em disco**: o que mais ocupa espaço, pasta por pasta (somente leitura).
- **Backup**: criar e listar pontos de restauração do Timeshift.
- **Aplicativos**: lista apps apt, Snap e Flatpak e desinstala com confirmação (mostra o que sai junto).
- **Inicialização automática**: liga/desliga apps que abrem no login.
- **Limpeza de cache**: miniaturas, `~/.cache`, lixeira, pacotes apt, logs, kernels antigos, snaps antigos, pacotes órfãos e runtimes Flatpak sem uso.
- **Informações do sistema**: monitor ao vivo (CPU, memória, rede, disco, processos) e dados do sistema.
- **Ajustes**: tema, botões da janela, relógio, dock, privacidade e organização do menu de aplicativos do GNOME (com desfazer).

Ações que exigem root usam `pkexec`; o app nunca pede sua senha. Toda ação destrutiva pede confirmação.

### Instalação
```bash
git clone https://github.com/Eduardo-Willian-Horst/NexoPlus.git
cd NexoPlus
./install.sh
```
Instala só para o seu usuário (sem sudo) e cria o atalho no menu.

Dependências (já vêm no Ubuntu Desktop; senão):
```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

### Remover
```bash
./install.sh --remover
```

## Licença
MIT. Veja o arquivo [LICENSE](LICENSE).
