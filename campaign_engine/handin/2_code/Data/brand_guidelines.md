# Brand and compliance guide (replacement)

This short guide was written for the public repository so the campaign demo can run. It is not the competition organizers' document.

## Tone

- Sound helpful and calm, and get to the point quickly.
- Use everyday words. Keep internal marketing terms and customer codes out of messages.
- Use the same name for the same thing every time, such as "rate plan" and "renewal".
- Show prices in NT$.
- Start with who the message is for, then what they get, then what to do next.

## Claims to avoid

Leave out promises that nobody can prove, in any wording. That covers claims of being the cheapest, the fastest or the only one, perfect coverage, certain rewards and prices that will never change. The exact blocked phrases are in `formosa/config/settings.toml`.

## Legal footer

The engine adds one of these lines to every message and checks it word for word. Both must match `formosa/config/settings.toml`.

Full footer:

> Plan details are governed by the formal contract and the latest published notice. Actual rates, offers, and terms of use are subject to the official website or in-store notice and may change without prior notification. For details, call 0800-XXX-XXX or visit a Formosa Telecom store.

Short footer, for SMS and LINE:

> Terms and conditions: formosa-telecom.example/terms
