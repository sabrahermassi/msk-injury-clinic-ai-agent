import { AccountCard } from "../auth/AccountPage";

// Looks like the app's log in, but checks nothing: the fields are filled in and locked, so nobody types a real password.
export default function DemoLogin({ onEnter }: { onEnter: () => void }) {
  return (
    <div className="demo-login">
      <AccountCard plain title="Log in" intro="The demo account is filled in for you.">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            onEnter();
          }}
        >
          <label>
            Email
            <input type="email" value="ellis.grey@example.com" autoComplete="off" readOnly />
          </label>
          <label>
            Password
            <input type="password" value="demo-account" autoComplete="off" readOnly />
          </label>
          <button type="submit" autoFocus>
            Log in
          </button>
        </form>
        <p className="foot">Demo only: the patients are made up and the answers are recorded.</p>
      </AccountCard>
    </div>
  );
}
