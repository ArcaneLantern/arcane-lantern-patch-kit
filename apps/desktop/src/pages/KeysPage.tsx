// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { useState } from "react";
import { Download, Ellipsis, FileKey, KeyRound, Lock, PenLine, Pin, Plus, Save, ShieldCheck, Trash, Upload } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Checkbox, Input, Label } from "@/components/ui/controls";
import { Segmented } from "@/components/ui/navigation";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/overlays";
import { DemoBanner, Note, PageHeader, SectionTitle } from "@/components/shell/bits";
import { HexId } from "@/components/feature/bits";
import { baseName, pickFile, pickSavePath } from "@/lib/api";
import { useRoute } from "@/lib/router";
import { cn, sleep } from "@/lib/utils";
import { DEMO_KEYS, DEMO_TRUSTED, type SigningKey } from "@/stubs/library";

function CreateKeyDialog({ open, onOpenChange, onCreate }: { open: boolean; onOpenChange: (v: boolean) => void; onCreate: (k: SigningKey) => void }) {
  const [name, setName] = useState("");
  const [store, setStore] = useState<"keychain" | "file">("keychain");
  const [pass, setPass] = useState("");
  const [pass2, setPass2] = useState("");
  const [backedUp, setBackedUp] = useState(false);
  const [step, setStep] = useState(0);
  const [keyId] = useState(() => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join(""));

  const reset = () => (setName(""), setPass(""), setPass2(""), setBackedUp(false), setStep(0));
  const okDetails = name.trim().length > 0 && (store === "keychain" || (pass.length >= 10 && pass === pass2));

  return (
    <Dialog open={open} onOpenChange={(v) => (onOpenChange(v), !v && reset())}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{step === 0 ? "Create a signing key" : "Back it up now"}</DialogTitle>
          <DialogDescription>
            {step === 0
              ? "An Ed25519 key that signs your card bundles. The public half goes on your camera with the loader; the secret half never leaves this computer."
              : "If this key is lost, a camera that trusts it can only be given new bundles after the loader is installed again with a new key."}
          </DialogDescription>
        </DialogHeader>

        {step === 0 ? (
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="kname">Name</Label>
              <Input id="kname" placeholder="e.g. Studio A7 IV" value={name} onChange={(e) => setName(e.target.value)} autoFocus />
            </div>
            <div className="space-y-1.5">
              <Label>Keep the secret key in</Label>
              <Segmented
                size="lg"
                value={store}
                onValueChange={(v) => setStore(v as "keychain" | "file")}
                options={[
                  { value: "keychain", label: "The system key store", note: "Credential Manager / Keychain / Secret Service" },
                  { value: "file", label: "A file, with a passphrase", note: "for moving between computers" },
                ]}
              />
            </div>
            {store === "file" && (
              <div className="grid grid-cols-2 gap-3 animate-in fade-in-0">
                <div className="space-y-1.5">
                  <Label htmlFor="p1">Passphrase</Label>
                  <Input id="p1" type="password" value={pass} onChange={(e) => setPass(e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="p2">Again</Label>
                  <Input id="p2" type="password" value={pass2} onChange={(e) => setPass2(e.target.value)} />
                </div>
                <p className={cn("col-span-2 text-[11.5px]", pass && pass === pass2 && pass.length >= 10 ? "text-works" : "text-muted-foreground")}>
                  At least 10 characters. {pass2 && pass !== pass2 ? "The two don't match." : ""}
                </p>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="rounded-lg border bg-background/50 px-4 py-3">
              <div className="text-[12px] text-muted-foreground">New key id</div>
              <HexId value={keyId} className="mt-1" />
            </div>
            <Button
              variant="secondary"
              onClick={() => pickSavePath("Back up the secret key", `${name || "key"}.alkey`, ["alkey"]).then((p) => p && (setBackedUp(true), toast("Backup saved (demo)", { description: baseName(p) })))}
            >
              <Save /> Save an encrypted backup…
            </Button>
            <label className="flex items-start gap-3 text-[13px]">
              <Checkbox checked={backedUp} onCheckedChange={(v) => setBackedUp(v === true)} className="mt-0.5" />
              I have a backup somewhere other than this computer.
            </label>
          </div>
        )}

        <DialogFooter>
          {step === 0 ? (
            <>
              <Button variant="ghost" onClick={() => onOpenChange(false)}>
                Cancel
              </Button>
              <Button disabled={!okDetails} onClick={async () => (await sleep(300), setStep(1))}>
                <KeyRound /> Create key
              </Button>
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={() => setStep(0)}>
                Back
              </Button>
              <Button
                disabled={!backedUp}
                onClick={() => {
                  onCreate({ id: keyId, name: name.trim(), keyId, created: new Date().toISOString().slice(0, 10), store, usedBy: [] });
                  onOpenChange(false);
                  reset();
                  toast.success("Key created (demo)", { description: name.trim() });
                }}
              >
                Done
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function DeleteKeyDialog({ k, onClose, onDelete }: { k: SigningKey | null; onClose: () => void; onDelete: () => void }) {
  const [typed, setTyped] = useState("");
  return (
    <Dialog open={!!k} onOpenChange={(v) => !v && (onClose(), setTyped(""))}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete “{k?.name}”?</DialogTitle>
          <DialogDescription>The secret key is removed from this computer. Bundles it signed stay valid; you can't sign new ones with it.</DialogDescription>
        </DialogHeader>
        {k && k.usedBy.length > 0 && <Note tone="danger" title="A camera's loader trusts this key">{k.usedBy.join(", ")}. Without it you'd have to install that loader again with a new key.</Note>}
        <div className="space-y-1.5">
          <Label htmlFor="del">Type the key's name to confirm</Label>
          <Input id="del" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={k?.name} autoComplete="off" />
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="destructive" disabled={typed !== k?.name} onClick={() => (onDelete(), setTyped(""))}>
            <Trash /> Delete key
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function KeysPage() {
  const { params } = useRoute();
  const [keys, setKeys] = useState(DEMO_KEYS);
  const [creating, setCreating] = useState(params.get("new") === "1");
  const [deleting, setDeleting] = useState<SigningKey | null>(null);

  return (
    <>
      <PageHeader
        icon={KeyRound}
        title="Keys"
        description="Your signing keys make bundles a camera will accept. Trusted keys let you check bundles other people made."
        actions={
          <>
            <Button variant="outline" onClick={() => pickFile("Import a public key", ["pub"], "ALANTERN.pub").then((f) => f && toast("Public key imported (demo)", { description: baseName(f) }))}>
              <Upload /> Import a public key…
            </Button>
            <Button onClick={() => setCreating(true)}>
              <Plus /> Create key
            </Button>
          </>
        }
      />
      <DemoBanner page="keys" />

      <SectionTitle aside={<span className="text-[12px] text-muted-foreground">Ed25519</span>}>My signing keys</SectionTitle>
      <div className="mb-8 grid grid-cols-1 gap-3 lg:grid-cols-2">
        {keys.map((k) => (
          <Card key={k.id} className="p-4">
            <div className="flex items-start gap-3">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl border bg-background/50">
                {k.store === "keychain" ? <ShieldCheck className="size-5 text-works" /> : <FileKey className="size-5 text-primary" />}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-[14.5px] font-semibold">{k.name}</span>
                  <Badge>{k.store === "keychain" ? "System key store" : "File · passphrase"}</Badge>
                </div>
                <HexId value={k.keyId} className="mt-1.5" />
                <div className="mt-2 text-[12px] text-muted-foreground">
                  Created {k.created}
                  {k.usedBy.length > 0 && <> · trusted by {k.usedBy.join(", ")}</>}
                </div>
              </div>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="ghost" size="icon-sm" aria-label="Key actions">
                    <Ellipsis />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => pickSavePath("Export public key", `${k.name}.pub`, ["pub"]).then((p) => p && toast("Public key exported (demo)"))}>
                    <Download /> Export public key…
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => pickSavePath("Back up secret key", `${k.name}.alkey`, ["alkey"]).then((p) => p && toast("Backup saved (demo)"))}>
                    <Lock /> Back up secret key…
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => toast("Rename (demo)")}>
                    <PenLine /> Rename
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => setDeleting(k)} className="text-unknown data-[highlighted]:text-unknown [&_svg]:!text-unknown">
                    <Trash /> Delete…
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </Card>
        ))}
      </div>

      <SectionTitle>Trusted keys</SectionTitle>
      <Card>
        <div className="divide-y">
          {DEMO_TRUSTED.map((t) => (
            <div key={t.id} className="flex items-start gap-3 px-4 py-3.5">
              <div className={cn("mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg border", t.pinned ? "border-primary/40 bg-primary/10 text-primary" : "bg-background/50 text-muted-foreground")}>
                {t.pinned ? <Pin className="size-4" /> : <KeyRound className="size-4" />}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[13.5px] font-medium">{t.label}</span>
                  {t.pinned && <Badge tone="primary">Built in</Badge>}
                  {t.pinned && !t.issued && <Badge tone="test">Not issued yet</Badge>}
                </div>
                <div className="mt-1">{t.issued === false ? <span className="text-[12px] text-muted-foreground">—</span> : <HexId value={t.keyId} />}</div>
                <p className="mt-1 text-[12px] text-muted-foreground">{t.note}</p>
              </div>
              {!t.pinned && <span className="text-[12px] text-muted-foreground">Added {t.added}</span>}
            </div>
          ))}
        </div>
      </Card>

      <CreateKeyDialog open={creating} onOpenChange={setCreating} onCreate={(k) => setKeys((ks) => [...ks, k])} />
      <DeleteKeyDialog k={deleting} onClose={() => setDeleting(null)} onDelete={() => (setKeys((ks) => ks.filter((x) => x.id !== deleting?.id)), setDeleting(null), toast("Key deleted (demo)"))} />
    </>
  );
}
