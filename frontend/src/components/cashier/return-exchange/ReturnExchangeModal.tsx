"use client";

import clsx from "clsx";
import { Search, Minus, Plus, X } from "lucide-react";
import { useState } from "react";

import { Button, Input, Modal, Select } from "@/components/ui";
import { ExchangeReceiptModal, type ExchangeReceiptData } from "./ExchangeReceiptModal";
import type { CashierProduct } from "./types";
import { CASHIER_RETURN_CONDITIONS, returnableQuantity } from "@/lib/return-exchange-utils";
import { formatCurrency } from "@/lib/currency";
import { sanitizeNumericInput } from "@/lib/form-validation";
import { useReturnExchange } from "@/hooks/use-return-exchange";

export function ReturnExchangeModal({ open, onClose, products, onCompleted }: { open: boolean; onClose: () => void; products: CashierProduct[]; onCompleted: () => void }) {
  const workflow = useReturnExchange({ open, products, onCompleted });
  const [receipt, setReceipt] = useState<ExchangeReceiptData | null>(null);
  const { originalSale, returnedItem, eligibility, availableQuantity, approvalRequired, approvalRequest, errors } = workflow;
  const selectedItems = originalSale?.items.filter((item) => Number(item.returnable_quantity ?? item.qty) > 0) ?? [];

  const close = () => { if (!workflow.isSubmitting) { workflow.reset(); onClose(); } };
  const complete = async () => {
    const result = await workflow.submit("complete");
    if (!result || result.kind !== "completed") return;
    setReceipt({ exchangeId: result.response.return.id, originalSale: result.sale, returnedItem: result.returnedItem, returnedQuantity: result.returnedQuantity, returnCredit: Number(result.response.return.refund_total), replacementSale: result.response.replacement_sale, replacementProducts: result.replacements.map((item) => ({ product: item.product, qty: Number(item.qty) })), balance: Number(result.response.return.customer_difference), condition: result.condition, approved: result.approved });
    close();
  };
  const requestApproval = async () => { await workflow.submit("request"); };
  const pending = approvalRequest?.status === "pending";
  const approved = approvalRequest?.status === "approved";
  const rejected = approvalRequest?.status === "rejected";
  const actionLabel = pending ? "Waiting for manager approval" : approved ? "Complete Return / Exchange" : approvalRequired ? "Request Manager Approval" : "Complete Return / Exchange";
  const action = approved || !approvalRequired ? complete : requestApproval;

  return <>
    <Modal open={open} onClose={close} title="Return / Exchange" subtitle="Find the original sale, then return items or add replacement products." size="lg" footer={<div className="flex w-full justify-end gap-2"><Button variant="ghost" onClick={close} disabled={workflow.isSubmitting}>Cancel</Button>{originalSale && <Button variant="success" onClick={() => void action()} loading={workflow.isSubmitting} disabled={pending || !returnedItem || !workflow.reason.trim() || workflow.effectiveQuantity < 1 || workflow.effectiveQuantity > availableQuantity}>{actionLabel}</Button>}</div>}>
      <div className="space-y-5">
        <section className="space-y-2">
          <Input label="Search original sale" placeholder="Receipt number or customer phone" value={workflow.query} error={errors.search} onChange={(event) => workflow.setQuery(event.target.value)} leadingIcon={<Search size={15} />} />
          {!originalSale && workflow.suggestions.length > 0 && <div className="max-h-48 overflow-auto rounded-lg border border-[var(--border-subtle)]">{workflow.suggestions.map((sale) => <button key={sale.id} type="button" className="w-full border-b border-[var(--border-subtle)] p-3 text-left hover:bg-[var(--gray-50)]" onClick={() => workflow.selectSale(sale)}><p className="font-bold">{sale.receipt_no}</p><p className="text-xs text-[var(--text-secondary)]">{sale.masked_customer_phone || "No phone"} · {sale.items.map((item) => item.product_name).join(", ")} · {formatCurrency(sale.total)}</p></button>)}</div>}
        </section>
        {originalSale && <>
          <section className="border-t border-[var(--border-subtle)] pt-4"><div className="flex items-start justify-between gap-3"><div><p className="font-bold">{originalSale.receipt_no}</p><p className="text-xs text-[var(--text-secondary)]">Customer: {originalSale.customer_phone || "No phone recorded"}</p></div><span className="text-xs font-semibold text-[var(--text-secondary)]">{eligibility?.status === "closed" ? "Return period closed" : `Return deadline: ${eligibility?.deadline.toLocaleDateString()}`}</span></div></section>
          {selectedItems.length ? <>
            <section className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
              <Select label="Returned item" value={workflow.returnedItem?.id ?? ""} error={errors.returnedItem} onChange={(event) => workflow.selectReturnedItem(event.target.value)} options={selectedItems.map((item) => ({ value: item.id, label: `${item.product_name} — available ${returnableQuantity(item.qty, item.returned_quantity ?? 0)} — paid ${formatCurrency(item.unit_price)}` }))} />
              {returnedItem && <div className="grid grid-cols-2 gap-3"><Input label="Return quantity" type="number" min="1" max={String(availableQuantity)} step="1" value={String(workflow.effectiveQuantity)} error={errors.quantity} onChange={(event) => workflow.setQuantity(sanitizeNumericInput(event.target.value, { allowDecimal: false }))} /><Select label="Return condition" value={workflow.condition} onChange={(event) => workflow.setCondition(event.target.value as typeof workflow.condition)} options={CASHIER_RETURN_CONDITIONS.map((option) => ({ value: option.value, label: option.label }))} /></div>}
              <p className="text-xs text-[var(--text-secondary)]">{CASHIER_RETURN_CONDITIONS.find((item) => item.value === workflow.condition)?.description}</p><label className="flex items-center gap-2 text-xs text-[var(--text-secondary)]"><input type="checkbox" checked={workflow.receiptConfirmed} onChange={(event) => workflow.setReceiptConfirmed(event.target.checked)} /> Customer has the original receipt</label>
            </section>
            <section className="space-y-3 border-t border-[var(--border-subtle)] pt-4"><Input label="Return reason" placeholder="Why is the customer returning this item?" value={workflow.reason} error={errors.reason} onChange={(event) => workflow.setReason(event.target.value)} />
              <div><Input label="Add replacement products" placeholder="Search product name or SKU..." value={workflow.replacementQuery} onChange={(event) => workflow.setReplacementQuery(event.target.value)} leadingIcon={<Search size={15} />} />
                {workflow.replacementQuery && <div className="mt-1 max-h-40 overflow-auto rounded-lg border border-[var(--border-subtle)]">{workflow.availableReplacementProducts.map((product) => <button key={product.id} type="button" onClick={() => workflow.addReplacement(product.id)} className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-[var(--gray-50)]"><span>{product.name} <span className="text-xs text-[var(--text-tertiary)]">{product.sku}</span></span><strong>{formatCurrency(product.selling_price)}</strong></button>)}</div>}</div>
              {workflow.replacementItems.length > 0 && <div className="space-y-2">{workflow.replacementItems.map(({ product, qty }) => <div key={product.id} className="flex items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] px-3 py-2"><div className="min-w-0"><p className="truncate font-semibold text-sm">{product.name}</p><p className="text-xs text-[var(--text-secondary)]">{product.sku} · {formatCurrency(product.selling_price)}</p></div><div className="flex items-center gap-1"><button type="button" aria-label={`Decrease ${product.name} quantity`} onClick={() => workflow.changeReplacementQuantity(product.id, -1)} className="p-1 text-[var(--text-secondary)]"><Minus size={15}/></button><span className="w-6 text-center text-sm font-bold">{qty}</span><button type="button" aria-label={`Increase ${product.name} quantity`} onClick={() => workflow.changeReplacementQuantity(product.id, 1)} className="p-1 text-[var(--text-secondary)]"><Plus size={15}/></button><button type="button" aria-label={`Remove ${product.name}`} onClick={() => workflow.changeReplacementQuantity(product.id, -Number(qty))} className="ml-1 p-1 text-[var(--danger-600)]"><X size={15}/></button></div></div>)}</div>}
            </section>
            <section className="space-y-1 border-t border-[var(--border-subtle)] pt-4 text-sm"><div className="flex justify-between"><span>Returned item credit</span><strong>{formatCurrency(workflow.returnCredit)}</strong></div><div className="flex justify-between"><span>Replacement items total</span><strong>{formatCurrency(workflow.replacementTotal)}</strong></div><div className="flex justify-between pt-1 text-base font-bold"><span>{workflow.balance > 0 ? "Customer pays" : workflow.balance < 0 ? "Refund due" : "Balance"}</span><span>{formatCurrency(Math.abs(workflow.balance))}</span></div></section>
            {approvalRequired && <section className={clsx("border-t border-[var(--border-subtle)] pt-4 text-sm", rejected && "text-[var(--danger-700)]")}><p className="font-semibold">{pending ? "Waiting for manager approval" : approved ? "Manager approved" : rejected ? "Manager rejected" : "Manager approval required"}</p>{!approvalRequest && <ul className="mt-1 list-disc pl-5 text-xs text-[var(--text-secondary)]">{workflow.approvalReasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}{approvalRequest?.reviewed_by_name && <p className="mt-1 text-xs">Reviewed by: {approvalRequest.reviewed_by_name}</p>}{rejected && approvalRequest.rejection_reason && <p className="mt-1 text-xs">Reason: {approvalRequest.rejection_reason}</p>}</section>}
            {(workflow.requestError) && <p className="text-xs text-[var(--danger-700)]">{workflow.requestError}</p>}
          </> : <p className="rounded-lg bg-[var(--warning-50)] p-3 text-sm text-[var(--warning-800)]">All items on this sale have already been fully returned.</p>}
        </>}
      </div>
    </Modal>
    <ExchangeReceiptModal data={receipt} onClose={() => setReceipt(null)} />
  </>;
}
