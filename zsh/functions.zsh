# Shell functions.

# A TUI that dies without cleaning up (an ssh session dropping under Claude
# Code, nvim or herdr) leaves its terminal modes switched on. Keys then arrive
# as kitty-protocol escapes ("c9;1:3u" for a plain "c") and mouse or focus
# events print as text. Switch those modes off before every prompt.
_reset_terminal_modes() {
  [[ -t 1 ]] || return
  # kitty keyboard off, mouse tracking off, focus events off, cursor visible
  printf '\e[<99u\e[=0u\e[?1000l\e[?1002l\e[?1003l\e[?1006l\e[?1004l\e[?25h'
}
autoload -Uz add-zsh-hook
add-zsh-hook precmd _reset_terminal_modes
