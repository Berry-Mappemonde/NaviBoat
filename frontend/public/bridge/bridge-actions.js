import { reviewActions } from "../runtime/action-transport.js";
import { demoAction, readActions, reviewDemo } from "../site-actions.js";

export function registerActions(registry) {
  for (const action of readActions) {
    registry.register({ ...action, availability: "bridge", callerOrigins: ["*"] });
  }
  registry.register({
    ...demoAction,
    availability: "bridge",
    callerOrigins: ["https://api.blueintelligence.online", "https://api.naviguide.fr"],
    confirmsInWindow: true,
    async execute(args, context) {
      const review = await reviewDemo(args);
      if (!review.ok) return review;
      const allowed = await reviewActions([{
        action: demoAction.name,
        description: `${review.title}. Simulated reservation. No payment.`,
        origin: location.origin, effect: demoAction.effect, arguments: args,
      }], `Review demo reservation requested by ${context.callerOrigin}`);
      if (!allowed) return { ok: false, reason: "Visitor declined the demo reservation." };
      return demoAction.execute(args, context);
    },
  });
}
