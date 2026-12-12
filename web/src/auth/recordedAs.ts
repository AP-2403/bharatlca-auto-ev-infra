/* How the API records the signed-in admin on a submission, decision, release or sign-off: display name and account
   number, e.g. "Asha (#12)", never the sign-in email (ingestion/contribute.py account_label, A-C-03). The four-eyes
   check compares the account numbers, so a renamed account is still the same person. */

type Who = { id?: number | null; name?: string | null } | null | undefined

/** The label the API will record for this account ('' when it cannot record one: a guest or no account). */
export function recordedAs(user: Who): string {
  if (user?.id == null) return ''
  let name = (user.name ?? '').split(/\s+/).filter(Boolean).join(' ').slice(0, 60)
  if (!name || name.includes('@')) name = 'account'
  return `${name} (#${user.id})`
}

/** Whether a recorded label (a submitter, say) names this account: by account number when it carries one. */
export function isMine(user: Who, label: string | null | undefined): boolean {
  if (user?.id == null || !label) return false
  const m = /\(#(\d+)\)$/.exec(label.trim())
  return m ? Number(m[1]) === user.id : label.trim().toLowerCase() === recordedAs(user).toLowerCase()
}
