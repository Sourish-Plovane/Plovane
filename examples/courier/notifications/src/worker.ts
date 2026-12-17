import { Kafka } from "kafkajs";
import { sendPush, sendSms, sendEmail } from "./channels";
import { render } from "./templates";

const kafka = new Kafka({ brokers: [process.env.KAFKA || "kafka:9092"] });
const TOPICS = ["order.created", "order.assigned", "order.picked_up", "order.delivered", "order.cancelled"];

// Listens to order events and tells the customer on the channels they chose.
export async function run() {
  const consumer = kafka.consumer({ groupId: "notifications" });
  await consumer.connect();
  for (const topic of TOPICS) await consumer.subscribe({ topic });
  await consumer.run({
    eachMessage: async ({ topic, message }) => {
      const event = JSON.parse(message.value!.toString());
      const text = render(topic, event);
      await Promise.allSettled([sendPush(event.customer, text), sendSms(event.phone, text), sendEmail(event.email, topic, text)]);
    },
  });
}

run().catch(err => { console.error(err); process.exit(1); });
