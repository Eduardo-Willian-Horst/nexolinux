# NexoLinux

Painel de configurações para Ubuntu (GTK4 + libadwaita), com visual nativo do GNOME.

## Seções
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

## Instalação
```bash
git clone https://github.com/Eduardo-Willian-Horst/nexolinux.git
cd nexolinux
./install.sh
```
Instala só para o seu usuário (sem sudo) e cria o atalho no menu.

Dependências (já vêm no Ubuntu Desktop; senão):
```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

## Remover
```bash
./install.sh --remover
```

## Licença
MIT. Veja o arquivo [LICENSE](LICENSE).
