// "4165550100" -> "(416) 555-0100"; anything else is shown as stored
export function formatPhone(phone: string | null): string {
  if (!phone || phone.length !== 10) return phone ?? "";

  return `(${phone.slice(0, 3)}) ${phone.slice(3, 6)}-${phone.slice(6)}`;
}