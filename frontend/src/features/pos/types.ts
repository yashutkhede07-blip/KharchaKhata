export interface Variant {
  id: string;
  name: string;
  price: number;
  stock: number;
  unit: string;
}

export interface CartItem {
  id: string;
  name: string;
  price: number;
  qty: number;
  unit: string;
  variantId?: string;
  discountType?: 'PERCENT' | 'FLAT';
  discountValue?: number;
  discountPaise?: number;
  discountReason?: string;
}

export interface HeldBillRecord {
  id: string;
  label: string;
  device_id: string;
  customer?: string;
  customer_name?: string;
  cart_data: CartItem[];
  notes?: string;
  created_at: string;
}

export interface CatalogItem {
  id: string;
  name: string;
  name_en?: string;
  name_hi?: string;
  category: string;
  price: number;
  packPrice?: number;
  stock: number;
  unit: string;
  quick_add_order?: number;
  variants?: Variant[];
}
