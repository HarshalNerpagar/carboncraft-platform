/** Website checkout records the product tier separately from the material/finish.
 * Do not infer contactless support from price, finish, service or generic NFC.
 */
export function orderCardTier(notes?: string | null): 'tapnpay' | 'classic' | null {
  const match = notes?.match(/(?:^|[·\n])\s*Tier:\s*(TapNpay Metal|Classic Metal)\s*(?=[·\n]|$)/i);
  if (!match) return null;
  return match[1].toLowerCase() === 'tapnpay metal' ? 'tapnpay' : 'classic';
}
