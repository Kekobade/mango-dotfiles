-- Minimal, fast, calm Neovim config (theme-matched + transparent for MangoWM)
vim.g.mapleader = " "
vim.g.maplocalleader = " "

local opt = vim.opt
opt.number = true
opt.relativenumber = true
opt.termguicolors = true
opt.cursorline = true
opt.signcolumn = "yes"
opt.scrolloff = 6
opt.sidescrolloff = 6
opt.wrap = true
opt.linebreak = true
opt.ignorecase = true
opt.smartcase = true
opt.hlsearch = true
opt.incsearch = true
opt.expandtab = true
opt.shiftwidth = 4
opt.tabstop = 4
opt.softtabstop = 4
opt.smartindent = true
opt.undofile = true
opt.splitright = true
opt.splitbelow = true
opt.updatetime = 300
opt.mouse = "a"
opt.clipboard = "unnamedplus"
opt.showmode = false
opt.pumheight = 10

-- Minimal statusline (zero plugin bloat)
opt.statusline = " %f %m%r%=%y  %l:%c  %p%% "

-- Keymaps
vim.keymap.set("n", "<leader>w", "<cmd>write<cr>", { desc = "Save" })
vim.keymap.set("n", "<leader>q", "<cmd>quit<cr>", { desc = "Quit" })
vim.keymap.set("n", "<leader>h", "<cmd>nohlsearch<cr>", { desc = "Clear highlight" })
vim.keymap.set("n", "<leader>e", "<cmd>Explore<cr>", { desc = "File explorer" })

-- Load MangoWM generated theme + live-reload when theme file changes
local theme_file = vim.fn.stdpath("config") .. "/lua/mango-theme.lua"
local last_mtime = 0

local function reload_mango_theme(force)
  local stat = vim.uv.fs_stat(theme_file)
  if not stat then
    return
  end
  local mtime = stat.mtime.sec
  if not force and mtime == last_mtime then
    return
  end
  last_mtime = mtime
  package.loaded["mango-theme"] = nil
  pcall(require, "mango-theme")
end

reload_mango_theme(true)
vim.api.nvim_create_user_command("MangoTheme", function()
  reload_mango_theme(true)
end, { desc = "Reload MangoWM theme" })
vim.keymap.set("n", "<leader>r", "<cmd>MangoTheme<cr>", { desc = "Reload theme" })

vim.api.nvim_create_autocmd({ "FocusGained", "BufEnter" }, {
  callback = function()
    reload_mango_theme(false)
  end,
})
