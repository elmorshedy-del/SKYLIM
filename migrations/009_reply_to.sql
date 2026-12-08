-- Who a reply reaches: the rider who wrote in, for the owner's copy of a contact or custom request.
-- NULL means the business's own address (data.BRAND["email"]), as for every other email.
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS reply_to text;
