import { randomUUID } from 'node:crypto';

export class SessionError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export class Sessions {
  #clients = {};
  #call = null;

  constructor({ clock = () => performance.now(), leaseMs = 15_000 } = {}) {
    this.clock = clock;
    this.leaseMs = leaseMs;
  }

  #expire() {
    const now = this.clock();
    for (const role of ['source', 'watch']) {
      if (this.#clients[role]?.until <= now) {
        delete this.#clients[role];
        this.#call = null;
      }
    }
  }

  #requireClient(role, client) {
    this.#expire();
    if (this.#clients[role]?.id !== client) {
      throw new SessionError(409, 'Phiên đã kết thúc hoặc thuộc thiết bị khác.');
    }
    this.#clients[role].until = this.clock() + this.leaseMs;
  }

  #pair() {
    this.#call = this.#clients.source && this.#clients.watch
      ? { id: randomUUID(), offer: null, answer: null }
      : null;
  }

  join(role, client) {
    this.#expire();
    const current = this.#clients[role];
    if (current && current.id !== client) {
      throw new SessionError(409, 'Vai trò này đang được sử dụng.');
    }
    this.#clients[role] = { id: client, until: this.clock() + this.leaseMs };
    if (!current) this.#pair();
    return this.state(role, client);
  }

  state(role, client) {
    this.#requireClient(role, client);
    return {
      call: this.#call?.id ?? null,
      description: (role === 'source' ? this.#call?.answer : this.#call?.offer) ?? null,
    };
  }

  signal(role, client, call, description) {
    this.#requireClient(role, client);
    if (this.#call?.id !== call) throw new SessionError(409, 'Phiên truyền đã thay đổi.');
    const type = role === 'source' ? 'offer' : 'answer';
    if (description.type !== type || (type === 'answer' && !this.#call.offer)) {
      throw new SessionError(422, 'Thứ tự trao đổi SDP không hợp lệ.');
    }
    const previous = this.#call[type];
    if (previous && previous.sdp !== description.sdp) {
      throw new SessionError(409, 'Phiên đã có SDP.');
    }
    this.#call[type] = description;
  }

  restart(role, client, call) {
    this.#requireClient(role, client);
    if (this.#call?.id === call) this.#pair();
  }

  leave(role, client) {
    if (this.#clients[role]?.id === client) {
      delete this.#clients[role];
      this.#call = null;
    }
  }
}
