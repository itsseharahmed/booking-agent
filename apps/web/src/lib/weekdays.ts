// the api stores monday as 0 and sunday as 6, matching python's date.weekday()
export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
] as const;

// the api returns "17:30:00" but a time input needs "17:30"
export function toTimeInput(value: string): string {
  return value.slice(0, 5);
}
