/** Runs one question at a time. As soon as another is asked, or `stop` is called, whatever comes back
 *  for the one before is ignored: it doesn't answer what is on the screen any more. */
export class Latest {
  private turn = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;

  ask<T>(question: () => Promise<T>, answered: (answer: T) => void, failed: (e: unknown) => void, delay = 0): void {
    this.stop();
    const mine = this.turn;
    const go = () => question().then((a) => mine === this.turn && answered(a), (e) => mine === this.turn && failed(e));
    if (delay) this.timer = setTimeout(go, delay);
    else void go();
  }

  stop(): void {
    clearTimeout(this.timer);
    this.turn++;
  }
}
