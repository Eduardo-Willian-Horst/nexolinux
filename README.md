# NexoLinux

Painel de configurações para Ubuntu (GTK4 + libadwaita), com visual nativo do GNOME.

## Seções
- **Aplicativos**: lista apps apt, Snap e Flatpak e desinstala com confirmação (mostra o que sai junto).
- **Inicialização automática**: liga/desliga apps que abrem no login.
- **Limpeza de cache**: miniaturas, `~/.cache`, lixeira, pacotes apt, logs e runtimes Flatpak sem uso.
- **Informações do sistema**: monitor ao vivo (CPU, memória, rede, disco, processos) e dados do sistema.
- **Ajustes**: remove os espaços em branco do menu de aplicativos do GNOME (com opção de desfazer).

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
