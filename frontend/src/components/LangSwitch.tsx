import clsx from 'clsx'
import { useApp } from '../store'
import type { Lang } from '../i18n'

// EN / PT switch (W14): changes all text instantly, no reload.
// On its own glass pill in the top bar on larger screens; inside the analyses menu on phones.
export default function LangSwitch({ className }: { className?: string }) {
  const lang = useApp((s) => s.lang)
  const setLang = useApp((s) => s.setLang)
  return (
    <div className={clsx('flex items-center gap-0.5', className)} role="radiogroup" aria-label="Language / Idioma">
      {(['en', 'pt'] as Lang[]).map((l) => (
        <button
          key={l}
          role="radio"
          aria-checked={lang === l}
          onClick={() => setLang(l)}
          className={clsx(
            'h-full rounded-[9px] px-2.5 font-mono text-xs uppercase transition-colors duration-150',
            lang === l ? 'bg-ember-500/15 text-ember-300' : 'text-fg-muted hover:text-fg',
          )}
        >
          {l}
        </button>
      ))}
    </div>
  )
}
