import { ref, watch } from 'vue'

type Theme = 'light' | 'dark'

const stored = localStorage.getItem('sbi:theme')
const prefersDark = window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false

/** 深浅色主题：记住用户的选择；没选过时跟随系统。 */
export const theme = ref<Theme>(stored === 'dark' || stored === 'light' ? stored : prefersDark ? 'dark' : 'light')

function apply(value: Theme) {
  document.documentElement.classList.toggle('dark', value === 'dark')
  document.documentElement.style.colorScheme = value
}

watch(theme, (value) => {
  localStorage.setItem('sbi:theme', value)
  apply(value)
})
apply(theme.value)

export function toggleTheme() {
  theme.value = theme.value === 'dark' ? 'light' : 'dark'
}

export function useTheme() {
  return { theme, toggleTheme }
}
