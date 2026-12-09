"""Private per-trial observer. No player-facing endpoint or state mutation."""
import asyncio
class Observer:
    async def install(self,page,plan,base):
        self.events=[];self.errors=[];self.ids={};self.resolved=set();self.jobs=set()
        cd=await page.context.new_cdp_session(page)
        await cd.send("Debugger.enable")
        async def paused(event):
            try:
                for bp in event["hitBreakpoints"]:
                    role,obs=self.ids[bp]
                    value=await cd.send("Debugger.evaluateOnCallFrame",dict(callFrameId=event["callFrames"][0]["callFrameId"],expression=obs["field"],throwOnSideEffect=True,returnByValue=True))
                    if "exceptionDetails" in value or "value" not in value["result"]:raise ValueError("Unreadable field")
                    self.events.append(dict(role=role,value=value["result"]["value"],expected=obs["equals"]))
            except Exception as exc:self.errors.append(str(exc))
            finally:await cd.send("Debugger.resume")
        def dispatch(event):
            job=asyncio.create_task(paused(event));self.jobs.add(job);job.add_done_callback(self.jobs.discard)
        cd.on("Debugger.paused",dispatch)
        cd.on("Debugger.breakpointResolved",lambda e:self.resolved.add(e["breakpointId"]))
        for role in ("baseline","success"):
            obs=plan[role]
            bp=await cd.send("Debugger.setBreakpointByUrl",dict(url=base+obs["file"],lineNumber=obs["line"],columnNumber=obs["column"]))
            self.ids[bp["breakpointId"]]=(role,obs)
    def reward(self):
        if self.errors or len(self.resolved)!=2 or not self.events or self.events[0]["role"]!="baseline" or self.events[0]["value"]!=self.events[0]["expected"]:raise RuntimeError("Observer not ready")
        won=False
        for event in self.events:
            if event["role"]=="baseline":won=False
            elif event["value"]==event["expected"]:won=True
        return int(won)
