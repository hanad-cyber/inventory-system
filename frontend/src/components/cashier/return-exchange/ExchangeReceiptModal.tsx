"use client";

import { Button, Modal } from "@/components/ui";
import { formatCurrency } from "@/lib/currency";

import type { CashierProduct, OriginalSale, OriginalSaleItem, ReturnCondition } from "./types";

type ExchangeReceiptData = {
  exchangeId: string;
  originalSale: OriginalSale;
  returnedItem: OriginalSaleItem;
  returnedQuantity: number;
  returnCredit: number;
  replacementSale: OriginalSale | null;
  replacementProducts: Array<{ product: CashierProduct; qty: number }>;
  balance: number;
  condition: ReturnCondition;
  approved: boolean;
};

function maskedPhone(sale: OriginalSale) {
  if (sale.masked_customer_phone) return sale.masked_customer_phone;
  const phone = sale.customer_phone ?? "";
  return phone ? `${phone.slice(0, 3)}***${phone.slice(-4)}` : "";
}

export function ExchangeReceiptModal({ data, onClose }: { data: ExchangeReceiptData | null; onClose: () => void }) {
  const print = () => {
    if (!data) return;
    const escape = (value: string) => value.replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" })[character] ?? character);
    const receiptNo = data.replacementSale?.receipt_no ?? `EX-${data.exchangeId.slice(-8).toUpperCase()}`;
    const balanceLabel = data.balance >= 0 ? "Customer paid" : "Refund due";
    const newItem = data.replacementSale && data.replacementProducts.length
      ? data.replacementProducts.map(({ product, qty }) => `${escape(product.name)} × ${qty}`).join("<br>")
      : "Refund only — $0.00";
    const phone = maskedPhone(data.originalSale);
    const html = `<!DOCTYPE html><html><head><title>Exchange ${receiptNo}</title><style>@media print{@page{margin:4mm;size:80mm auto}}body{width:72mm;margin:0 auto;padding:6mm 2mm;font:12px/1.4 'Courier New',monospace;color:#000}.center{text-align:center}.logo{display:block;width:48mm;max-height:18mm;object-fit:contain;margin:0 auto 3px;filter:grayscale(100%)}.line{border-top:1px dashed #000;margin:6px 0}.row{display:flex;justify-content:space-between;gap:4px;margin:3px 0}.total{font-size:14px;font-weight:bold}</style></head><body><div class="center"><img class="logo" src="${window.location.origin}/branding/al-raxma-logo.png" alt="AL-RAXMA"><strong>AL-RAXMA ELECTRONICS</strong><div>Hargeisa, Somaliland</div><div>EXCHANGE RECEIPT</div></div><div class="line"></div><div>Exchange receipt: ${escape(receiptNo)}</div><div>Original receipt: ${escape(data.originalSale.receipt_no)}</div>${phone ? `<div>Customer: ${escape(phone)}</div>` : ""}<div class="line"></div><div class="row"><span>${escape(data.returnedItem.product_name)} × ${data.returnedQuantity}</span><strong>-${formatCurrency(data.returnCredit)}</strong></div><div>New item: ${newItem}</div><div class="line"></div><div class="row total"><span>${balanceLabel}</span><span>${formatCurrency(Math.abs(data.balance))}</span></div>${data.approved ? "<div>Manager approved</div>" : ""}</body></html>`;
    const printWindow = window.open("", "_blank", "width=350,height=600");
    if (!printWindow) return;
    printWindow.document.write(html);
    printWindow.document.close();
    printWindow.onload = () => { printWindow.focus(); printWindow.print(); };
  };

  return (
    <Modal open={Boolean(data)} onClose={onClose} title="Exchange receipt" subtitle="The return and replacement were completed together." size="sm" footer={<div className="flex w-full justify-end gap-2"><Button variant="ghost" onClick={onClose}>Close</Button><Button variant="success" onClick={print}>Print receipt</Button></div>}>
      {data && <div className="space-y-2 rounded-xl bg-[var(--surface-ground)] p-4 text-sm"><p>Original receipt: <strong>{data.originalSale.receipt_no}</strong></p><p>Exchange receipt: <strong>{data.replacementSale?.receipt_no ?? `EX-${data.exchangeId.slice(-8).toUpperCase()}`}</strong></p><p>Returned: <strong>{data.returnedItem.product_name} × {data.returnedQuantity}</strong> · -{formatCurrency(data.returnCredit)}</p><div><p>Replacement items:</p>{data.replacementProducts.length ? data.replacementProducts.map(({ product, qty }) => <p key={product.id} className="ml-2">{product.name} × {qty}</p>) : <p className="ml-2">Refund only</p>}</div><p className="font-bold">{data.balance >= 0 ? "Customer paid" : "Refund due"}: {formatCurrency(Math.abs(data.balance))}</p></div>}
    </Modal>
  );
}

export type { ExchangeReceiptData };
