import { AlertTriangle, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { DrugDialog } from '@/components/medicines/DrugDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { atLeast, useMe } from '@/lib/auth'
import { ingredientsText, useDrugs } from '@/lib/medicines'
import { cn } from '@/lib/utils'

/** The clinic's medicines and their dose rules (requirements §4). */
export function MedicinesPage() {
  const [search, setSearch] = useState('')
  const [showOff, setShowOff] = useState(false)
  const [adding, setAdding] = useState(false)
  const drugs = useDrugs(showOff)
  const { data: me } = useMe()
  const navigate = useNavigate()
  const isDoctor = me ? atLeast(me.role, 'doctor') : false

  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  const shown = (drugs.data ?? []).filter((drug) => {
    const text = `${drug.name} ${ingredientsText(drug)}`.toLowerCase()
    return words.every((word) => text.includes(word))
  })

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-start gap-4">
        <div className="min-w-64 flex-1">
          <h1 className="text-2xl font-semibold">Medicines</h1>
          <p className="text-sm text-muted-foreground">
            The clinic's list. Picking one in a visit fills in its dose from its live rules, or its
            usual dose. A doctor adds and changes medicines and their rules, tries each rule on the
            sample patients, and makes it live.
          </p>
        </div>
        {isDoctor && (
          <Button onClick={() => setAdding(true)}>
            <Plus /> Add a medicine
          </Button>
        )}
      </div>
      {adding && (
        <DrugDialog
          drug={null}
          onClose={() => setAdding(false)}
          onSaved={(saved) => navigate(`/medicines/${saved.id}`)}
        />
      )}

      <div className="flex flex-wrap items-center gap-4">
        <Input
          aria-label="Search medicines"
          placeholder="Search by name or ingredient"
          className="max-w-sm"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Label className="font-normal">
          <Checkbox
            aria-label="Show medicines turned off"
            checked={showOff}
            onCheckedChange={(checked) => setShowOff(checked === true)}
          />
          Show medicines turned off
        </Label>
      </div>

      {drugs.isPending ? (
        <p className="text-muted-foreground">Loading…</p>
      ) : shown.length === 0 ? (
        <p className="text-muted-foreground">
          {search ? 'No medicine matches.' : 'No medicines yet.'}
        </p>
      ) : (
        <Card className="gap-0 divide-y py-0">
          {shown.map((drug) => {
            const usual = [drug.dose, drug.frequency, drug.timing, drug.duration].filter(Boolean)
            return (
              <Link
                key={drug.id}
                to={`/medicines/${drug.id}`}
                className={cn('grid gap-1 p-3 hover:bg-muted/50', !drug.is_active && 'opacity-60')}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{drug.name}</span>
                  {drug.live_rules > 0 && <Badge>{rulesText(drug.live_rules, 'live')}</Badge>}
                  {drug.draft_rules > 0 && (
                    <Badge variant="outline">{rulesText(drug.draft_rules, 'draft')}</Badge>
                  )}
                  {!drug.is_active && <Badge variant="secondary">Turned off</Badge>}
                </div>
                <p className="text-sm text-muted-foreground">
                  {[drug.form_label, ingredientsText(drug), usual.join(' · ')]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
                {drug.banned_warning && (
                  <p className="flex items-center gap-1 text-sm font-medium text-destructive">
                    <AlertTriangle className="size-4 shrink-0" /> {drug.banned_warning}
                  </p>
                )}
              </Link>
            )
          })}
        </Card>
      )}
    </div>
  )
}

function rulesText(count: number, kind: string): string {
  return `${count} ${kind} ${count === 1 ? 'rule' : 'rules'}`
}
