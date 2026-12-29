"""The Cyberwave extras. They run in the background, so bad wifi never stops the game."""
import queue
import threading


class Cloud:
    def __init__(self, twin=None, client=None, workflow_id=None):
        self.twin, self.client, self.workflow_id = twin, client, workflow_id
        self.advice, self.errors = {}, 0
        self.q = queue.Queue(maxsize=50)
        if twin is not None or client is not None:        # without Cyberwave there is nothing to send
            threading.Thread(target=self._work, daemon=True).start()

    def event(self, name, text, severity="info", **data):
        """Shows up as an alert on the arm's twin."""
        if self.twin is not None:
            self._put(lambda: self.twin.alerts.create(
                name=name, description=text, alert_type="stubborn_" + name.lower().replace(" ", "_"),
                severity=severity, category="business", metadata=data, force=True))

    def ask_coach(self, **facts):
        """Runs your Cyberwave workflow, for example at the end of a round."""
        if self.client is not None and self.workflow_id:
            def job():
                run = self.client.workflows.trigger(self.workflow_id, inputs=facts)
                run.wait(timeout=45)
                self.advice = run.result or {}
            self._put(job)

    def _put(self, job):
        try:
            self.q.put_nowait(job)
        except queue.Full:
            self.errors += 1

    def _work(self):
        while True:
            job = self.q.get()
            try:
                job()
            except Exception as e:                 # extras must never break the game
                self.errors += 1
                print(f"  (cloud: {type(e).__name__}: {e})")
            finally:
                self.q.task_done()
