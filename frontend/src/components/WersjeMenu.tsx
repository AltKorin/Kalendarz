import { router } from "@inertiajs/react";
import { Potwierdz } from "@/components/Potwierdz";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export type Wersja = { id: number; kiedy: string; autor: string; opis: string; nazwa: string; zmiany: string[]; aktualna: boolean };

/** Lista wersji menu od najnowszej: co się zmieniło i „Przywróć” (przywrócenie dopisuje nową wersję — nic nie przepada). */
export function WersjeMenu({ wersje, url, co }: { wersje: Wersja[]; url: (id: number) => string; co: string }) {
  if (!wersje.length) return null;
  return (
    <details className="nie-drukuj mb-5 rounded-xl border bg-card px-4 py-3 text-sm">
      <summary className="cursor-pointer font-semibold">
        Wersje menu ({wersje.length}) <span className="font-normal text-muted-foreground">— co i kiedy się zmieniało, cofanie zmian</span>
      </summary>
      <ol className="mt-3 space-y-3">
        {wersje.map((w) => (
          <li key={w.id} className="flex flex-wrap items-start justify-between gap-3 border-t pt-3 first:border-0 first:pt-0">
            <div className="min-w-0 space-y-1">
              <p>
                <b>{w.kiedy}</b>{w.autor && <> · {w.autor}</>}{w.opis && <> · {w.opis}</>}
                {w.aktualna && <Badge variant="secondary" className="ml-2">obecna</Badge>}
              </p>
              <ul className="text-muted-foreground">
                {w.zmiany.slice(0, 8).map((z, i) => <li key={i}>{z}</li>)}
                {w.zmiany.length > 8 && <li>…i {w.zmiany.length - 8} innych zmian</li>}
              </ul>
            </div>
            {!w.aktualna && (
              <Potwierdz przycisk={<Button size="sm" variant="outline">Przywróć</Button>}
                tytul={`Przywrócić wersję z ${w.kiedy}?`}
                skutek={`${co} wróci do dań, etapów i cen z tej wersji. Obecny stan zostanie na liście wersji, więc w każdej chwili można do niego wrócić.`}
                tak="Przywróć" wariant="default" onTak={() => router.post(url(w.id), {}, { preserveScroll: true })} />
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}
