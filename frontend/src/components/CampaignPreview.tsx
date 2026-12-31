import { useEffect, useId, useRef, useState } from "react";
import type { CampaignCopyPreview } from "../data/contracts";
import "./campaign-preview.css";

const fieldLabels = { subject: "Subject", title: "Title", headline: "Headline", cta: "Call to action" };

export default function CampaignPreview({ preview, focusOnMount = false }: { preview: CampaignCopyPreview; focusOnMount?: boolean }) {
  const heading = useId();
  const panel = useRef<HTMLElement>(null);
  const [selected, setSelected] = useState<number>();
  const variant = preview.variants.find(item => item.number === selected)
    ?? preview.variants.find(item => item.recommended);
  useEffect(() => {
    if (focusOnMount) panel.current?.focus();
  }, [focusOnMount]);
  if (!variant) return null;

  return (
    <section className="campaign-preview" aria-labelledby={heading} ref={panel} tabIndex={focusOnMount ? -1 : undefined}>
      <header>
        <span className="data-flag">{preview.demo ? "Demo draft" : "Pending marketer approval"}</span>
        <h4 id={heading}>Campaign preview</h4>
        <p className="campaign-preview-idea">{preview.idea}</p>
      </header>
      <dl className="campaign-preview-details">
        <div><dt>Target audience</dt><dd>{preview.audience}</dd></div>
        <div><dt>Offer</dt><dd><strong>{preview.offer}</strong> · {preview.offerTerms}</dd></div>
        <div><dt>Channel</dt><dd>{preview.channel}</dd></div>
      </dl>
      <div className="campaign-preview-copy">
        <h5>{preview.channel === "Outbound Call" ? "Call script" : "Customer message"}</h5>
        <p className="campaign-preview-source">
          {(variant.copySource ?? preview.copySource) === "ai" ? "AI-drafted wording checked by the engine" : "Template wording checked by the engine"}
        </p>
        {preview.variants.length > 1 && (
          <label>
            Message variant
            <select value={variant.number} onChange={event => setSelected(Number(event.target.value))}>
              {preview.variants.map(item => (
                <option key={item.number} value={item.number}>
                  {item.recommended ? "Recommended" : item.careOnly ? "Care only" : `Variant ${item.number}`}
                </option>
              ))}
            </select>
          </label>
        )}
        {variant.fields.map(({ field, text }) => (
          <p key={field}><strong>{fieldLabels[field]}</strong><br />{text}</p>
        ))}
        <p className="campaign-preview-body">{variant.body}</p>
        {preview.agentRules && (
          <details>
            <summary>Instructions for the caller</summary>
            <p>{preview.agentRules}</p>
          </details>
        )}
      </div>
      {preview.brandChecked && <p className="hint"><strong>Formosa brand checks passed.</strong> Review tone and consent before approving outreach.</p>}
      {preview.demo ? <p className="hint">Invented inputs for demonstration. Do not use this draft for outreach.</p>
        : !preview.brandChecked && <p className="hint">Review consent and approve the wording before any outreach.</p>}
    </section>
  );
}
