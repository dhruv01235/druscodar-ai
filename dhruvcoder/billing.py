import os
from . import db
PLANS={
 "free":{"name":"Free","price_inr":0,"agents":6,"runs_per_day":20,"features":["1 workspace","Demo + BYO key","Community support"]},
 "pro":{"name":"Pro","price_inr":499,"agents":6,"runs_per_day":500,"features":["Unlimited workspaces","All model providers","Checkpoint/rollback","Priority support"]},
 "team":{"name":"Team","price_inr":1499,"agents":6,"runs_per_day":5000,"features":["Team workspaces","Admin metrics","Audit log","SSO roadmap"]},
}
def checkout(user_id,plan):
    if plan not in PLANS: raise ValueError("invalid plan")
    mode="razorpay_test" if os.environ.get("RAZORPAY_KEY_ID") else ("demo" if os.environ.get("DHRUVCODER_DEMO_BILLING")=="1" or plan=="free" else "unpaid")
    ref=f"{mode}-{user_id}-{plan}"
    sid=db.execute("INSERT INTO subscriptions(user_id,plan,status,provider,provider_ref) VALUES(?,?,?,?,?)",
                   (user_id,plan,"active" if mode=="demo" else "pending",mode,ref))
    if mode=="demo": db.execute("UPDATE users SET plan=? WHERE id=?",(plan,user_id))
    db.audit(user_id,"checkout",plan)
    return {"subscription_id":sid,"plan":plan,"mode":mode,"amount_inr":PLANS[plan]["price_inr"],
            "note":"Demo mode: plan activate ho gaya." if mode=="demo" else ("Payment pending: Razorpay keys configure karo, bina payment plan activate nahi hoga." if mode=="unpaid" else "Razorpay order hook ready (test mode).")}
