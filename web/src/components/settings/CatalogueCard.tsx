import { Pencil, Plus } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { formatMoney } from '@/lib/format'
import {
  type CatalogueItem,
  type CatalogueKind,
  useCatalogue,
  useSaveCatalogueItem,
} from '@/lib/settings'
import { cn } from '@/lib/utils'

const WORDS: Record<CatalogueKind, { title: string; one: string; about: string; hint: string }> = {
  test: {
    title: 'Tests',
    one: 'test',
    about: 'Tests a visit can order, such as a CBC or an X-ray, and what the clinic charges.',
    hint: 'e.g. Fasting for 8–10 hours',
  },
  procedure: {
    title: 'Procedures',
    one: 'procedure',
    about: 'Procedures done in the clinic, such as a dressing, and what the clinic charges.',
    hint: 'e.g. Keep the dressing dry for 2 days',
  },
}

/**
 * The clinic's test or procedure list with prices (D-0013, D-0014). An item no
 * longer offered is turned off rather than deleted, so old visits keep it. A
 * finished visit's bill keeps the price it was given.
 */
export function CatalogueCard({ kind, canChange }: { kind: CatalogueKind; canChange: boolean }) {
  const items = useCatalogue(kind)
  // undefined: nothing open; null: a new item.
  const [editing, setEditing] = useState<CatalogueItem | null | undefined>(undefined)
  const words = WORDS[kind]

  return (
    <Card>
      <CardHeader>
        <CardTitle>{words.title}</CardTitle>
        <CardDescription>{words.about}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-2">
        {items.data?.length === 0 && (
          <p className="text-sm text-muted-foreground">No {words.one}s yet.</p>
        )}
        <div className="divide-y">
          {items.data?.map((item) =>
            editing?.id === item.id ? (
              <ItemForm
                key={item.id}
                kind={kind}
                item={item}
                onDone={() => setEditing(undefined)}
              />
            ) : (
              <div
                key={item.id}
                className={cn('flex items-center gap-3 py-2', !item.is_active && 'opacity-60')}
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">
                    {item.name} {!item.is_active && <Badge variant="secondary">Turned off</Badge>}
                  </p>
                  {item.instructions && (
                    <p className="text-xs text-muted-foreground">{item.instructions}</p>
                  )}
                </div>
                <span className="text-sm tabular-nums">
                  {item.price != null ? formatMoney(item.price) : '—'}
                </span>
                {canChange && (
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label={`Change ${item.name}`}
                    onClick={() => setEditing(item)}
                  >
                    <Pencil />
                  </Button>
                )}
              </div>
            ),
          )}
        </div>
        {canChange &&
          (editing === null ? (
            <ItemForm kind={kind} item={null} onDone={() => setEditing(undefined)} />
          ) : (
            <div>
              <Button variant="outline" size="sm" onClick={() => setEditing(null)}>
                <Plus /> Add a {words.one}
              </Button>
            </div>
          ))}
      </CardContent>
    </Card>
  )
}

function ItemForm({
  kind,
  item,
  onDone,
}: {
  kind: CatalogueKind
  item: CatalogueItem | null
  onDone: () => void
}) {
  const save = useSaveCatalogueItem(kind)
  const words = WORDS[kind]
  const [name, setName] = useState(item?.name ?? '')
  const [instructions, setInstructions] = useState(item?.instructions ?? '')
  const [price, setPrice] = useState(item?.price != null ? String(Number(item.price)) : '')
  const [active, setActive] = useState(item?.is_active ?? true)
  const priceOk = price.trim() === '' || (Number.isFinite(Number(price)) && Number(price) >= 0)

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(
      {
        id: item?.id ?? null,
        body: {
          name: name.trim(),
          instructions,
          price: price.trim() === '' ? null : Number(price),
          is_active: active,
        },
      },
      { onSuccess: onDone },
    )
  }

  return (
    <form onSubmit={submit} className="grid gap-2 rounded-lg border p-3">
      <div className="flex flex-wrap gap-2">
        <Input
          aria-label={`${words.one} name`}
          placeholder="Name"
          className="min-w-48 flex-1"
          maxLength={200}
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <div className="flex items-center gap-1">
          <span className="text-sm text-muted-foreground">₹</span>
          <Input
            aria-label={`${words.one} price`}
            inputMode="decimal"
            placeholder="No charge"
            className="w-28"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
        </div>
      </div>
      <Input
        aria-label={`${words.one} instructions`}
        placeholder={`Instructions copied into the visit, ${words.hint}`}
        maxLength={300}
        value={instructions}
        onChange={(e) => setInstructions(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-3">
        {item && (
          <Label className="font-normal">
            <Checkbox
              aria-label={`${words.one} in use`}
              checked={active}
              onCheckedChange={(checked) => setActive(checked === true)}
            />
            In use
          </Label>
        )}
        <div className="ml-auto flex gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onDone}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={!name.trim() || !priceOk || save.isPending}>
            {item ? 'Save' : 'Add'}
          </Button>
        </div>
      </div>
    </form>
  )
}
