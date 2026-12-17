// Push, SMS and email senders; each gives up quietly when the customer has no address for it.
export async function sendPush(customer: string | undefined, text: string) {
  if (!customer) return;
  await fetch(process.env.PUSH_URL || "http://push:9000/send", { method: "POST", body: JSON.stringify({ to: customer, text }) });
}

export async function sendSms(phone: string | undefined, text: string) {
  if (!phone) return;
  await fetch(process.env.SMS_URL || "http://sms:9001/messages", { method: "POST", body: JSON.stringify({ to: phone, body: text }) });
}

export async function sendEmail(email: string | undefined, subject: string, text: string) {
  if (!email) return;
  await fetch(process.env.MAIL_URL || "http://mail:9002/send", { method: "POST", body: JSON.stringify({ to: email, subject, text }) });
}
