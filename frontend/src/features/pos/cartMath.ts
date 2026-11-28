import type { CartItem } from './types';

/** Compute net subtotal for a single cart line after percent or flat discount. */
export function getLineSubtotal(item: CartItem): number {
  const gross = item.price * item.qty;
  let disc = 0;
  if (item.discountType === 'PERCENT' && item.discountValue) {
    disc = (gross * item.discountValue) / 100;
  } else if (item.discountType === 'FLAT' && item.discountValue) {
    disc = item.discountValue;
  }
  return Math.max(0, gross - disc);
}

/** Compute net total across all cart items. */
export function getCartTotal(cart: CartItem[]): number {
  return cart.reduce((sum, item) => sum + getLineSubtotal(item), 0);
}

/** Compute cash change due given payment mode, tendered cash, and total amount. */
export function getChangeDue(
  paymentMode: string,
  tenderedCash: number | '',
  totalAmount: number
): number {
  if (paymentMode === 'CASH' && typeof tenderedCash === 'number' && tenderedCash >= totalAmount) {
    return tenderedCash - totalAmount;
  }
  return 0;
}
