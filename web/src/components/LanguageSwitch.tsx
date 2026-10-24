import type { Lang } from '@/lib/i18n'
import { cn } from '@/lib/utils'

export function LanguageSwitch({ lang, onChange }: { lang: Lang; onChange: (lang: Lang) => void }) {
  const options: { value: Lang; label: string }[] = [
    { value: 'hi', label: 'हिन्दी' },
    { value: 'en', label: 'English' },
  ]
  return (
    <div className="inline-flex rounded-lg border p-0.5 text-sm">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          onClick={() => onChange(option.value)}
          className={cn(
            'rounded-md px-3 py-1',
            lang === option.value ? 'bg-primary text-primary-foreground' : 'text-muted-foreground',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
