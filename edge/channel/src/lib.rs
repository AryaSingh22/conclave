//! One prepaid, unidirectional channel per immutable contract instance.
//! Funding is a regular bank send so the delegated key needs no Wasm permission.
use cosmwasm_schema::cw_serde;
use cosmwasm_std::{
    coin, ensure, entry_point, from_json, to_json_binary, to_json_vec, BankMsg, Binary, Deps,
    DepsMut, Env, MessageInfo, Response, StdError, StdResult, Uint128,
};

const DENOM: &str = "uusdc";
const STATE: &[u8] = b"channel";

#[cw_serde]
pub struct Terms {
    pub payer: String,
    pub key: Binary,
    pub price: u64,
    pub capacity: u32,
    pub expires: u64,
    pub sha256: String,
}

#[cw_serde]
pub struct Channel {
    pub terms: Terms,
    pub payee: String,
    // None while open. Zero means expired and refunded.
    pub closed_at_units: Option<u32>,
}

#[cw_serde]
pub enum ExecuteMsg {
    Settle { units: u32, signature: Binary },
    Refund {},
}

#[cw_serde]
pub struct QueryMsg {}

#[cw_serde]
pub struct Status {
    pub channel: Channel,
    pub balance: Uint128,
    pub height: u64,
    pub chain: String,
}

fn load(deps: Deps) -> StdResult<Channel> {
    from_json(
        deps.storage
            .get(STATE)
            .ok_or_else(|| StdError::not_found("channel"))?,
    )
}

impl Channel {
    fn cost(&self, units: u32) -> u128 {
        u128::from(units) * u128::from(self.terms.price)
    }

    fn voucher(&self, env: &Env, units: u32) -> String {
        let t = &self.terms;
        format!(
            "conclave-meter-v1|{}|{}|{}|{}|uusdc|{}|{}|{}|{}|{}",
            env.block.chain_id,
            env.contract.address,
            t.payer,
            self.payee,
            t.price,
            t.capacity,
            t.expires,
            t.sha256,
            units
        )
    }
}

#[entry_point]
pub fn instantiate(
    deps: DepsMut,
    env: Env,
    info: MessageInfo,
    terms: Terms,
) -> StdResult<Response> {
    let payer = deps.api.addr_validate(&terms.payer)?;
    ensure!(
        info.funds.is_empty()
            && payer != info.sender
            && payer != env.contract.address
            && terms.key.len() == 32
            && terms.price > 0
            && terms.capacity > 0
            && terms.expires > env.block.height
            && terms.expires <= 9_007_199_254_740_991
            && terms.sha256.len() == 64
            && terms
                .sha256
                .bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()),
        StdError::generic_err("invalid channel")
    );
    let c = Channel {
        terms,
        payee: info.sender.into_string(),
        closed_at_units: None,
    };
    ensure!(
        c.cost(c.terms.capacity) < 9_007_199_254_740_991,
        StdError::generic_err("capacity overflow")
    );
    deps.storage.set(STATE, &to_json_vec(&c)?);
    Ok(Response::new())
}

#[entry_point]
pub fn query(deps: Deps, env: Env, _: QueryMsg) -> StdResult<Binary> {
    to_json_binary(&Status {
        channel: load(deps)?,
        balance: deps
            .querier
            .query_balance(env.contract.address, DENOM)?
            .amount,
        height: env.block.height,
        chain: env.block.chain_id,
    })
}

#[entry_point]
pub fn execute(deps: DepsMut, env: Env, info: MessageInfo, msg: ExecuteMsg) -> StdResult<Response> {
    let mut c = load(deps.as_ref())?;
    let t = &c.terms;
    ensure!(
        info.funds.is_empty() && c.closed_at_units.is_none(),
        StdError::generic_err("closed or attached funds")
    );
    let balance = deps
        .querier
        .query_balance(&env.contract.address, DENOM)?
        .amount
        .u128();
    let units = match msg {
        ExecuteMsg::Settle { units, signature } => {
            // Only the merchant may select the final authorization. An observer
            // cannot race it with an earlier, lower signed voucher.
            ensure!(
                info.sender.as_str() == c.payee
                    && env.block.height < t.expires
                    && units > 0
                    && units <= t.capacity
                    && balance >= c.cost(t.capacity),
                StdError::generic_err("cannot settle")
            );
            let valid = deps
                .api
                .ed25519_verify(c.voucher(&env, units).as_bytes(), &signature, &t.key)
                .map_err(|_| StdError::generic_err("malformed voucher"))?;
            ensure!(valid, StdError::generic_err("invalid signature"));
            units
        }
        ExecuteMsg::Refund {} => {
            ensure!(
                env.block.height >= t.expires && balance > 0,
                StdError::generic_err("refund unavailable")
            );
            0
        }
    };
    let due = c.cost(units);
    c.closed_at_units = Some(units);
    deps.storage.set(STATE, &to_json_vec(&c)?);
    let mut response = Response::new().add_attribute("units", units.to_string());
    for (recipient, amount) in [(c.payee, due), (c.terms.payer, balance - due)] {
        if amount > 0 {
            response = response.add_message(BankMsg::Send {
                to_address: recipient,
                amount: vec![coin(amount, DENOM)],
            });
        }
    }
    Ok(response)
}

#[cfg(test)]
mod tests {
    use super::*;
    use cosmwasm_std::{
        testing::{message_info, mock_dependencies, mock_env},
        Addr, CosmosMsg,
    };
    use ed25519_zebra::{SigningKey, VerificationKey};

    fn setup(deps: DepsMut, env: &Env) -> (Addr, Addr, SigningKey) {
        let key = SigningKey::from([0x77; 32]);
        let payer = cosmwasm_std::testing::MockApi::default().addr_make("payer");
        let merchant = cosmwasm_std::testing::MockApi::default().addr_make("merchant");
        let terms = Terms {
            payer: payer.to_string(),
            key: Binary::from(VerificationKey::from(&key).as_ref()),
            price: 10,
            capacity: 10,
            expires: env.block.height + 100,
            sha256: "b".repeat(64),
        };
        instantiate(deps, env.clone(), message_info(&merchant, &[]), terms).unwrap();
        (payer, merchant, key)
    }

    fn voucher(c: &Channel, env: &Env, key: &SigningKey, units: u32) -> ExecuteMsg {
        let signature = key
            .sign(c.voucher(env, units).as_bytes())
            .to_bytes()
            .to_vec()
            .into();
        ExecuteMsg::Settle { units, signature }
    }

    #[test]
    fn split_and_close_once() {
        let mut deps = mock_dependencies();
        let env = mock_env();
        let (payer, merchant, sk) = setup(deps.as_mut(), &env);
        let c = load(deps.as_ref()).unwrap();
        let msg = voucher(&c, &env, &sk, 7);
        let actor = message_info(&merchant, &[]);
        deps.querier
            .bank
            .update_balance(&env.contract.address, vec![coin(105, DENOM)]);
        let res = execute(deps.as_mut(), env.clone(), actor.clone(), msg.clone()).unwrap();
        assert_eq!(res.messages.len(), 2);
        for (i, (recipient, amount)) in [(merchant, 70), (payer, 35)].into_iter().enumerate() {
            assert_eq!(
                res.messages[i].msg,
                CosmosMsg::Bank(BankMsg::Send {
                    to_address: recipient.to_string(),
                    amount: vec![coin(amount, DENOM)]
                })
            );
        }
        assert!(execute(deps.as_mut(), env, actor, msg).is_err());
    }

    #[test]
    fn invalid_claims_leave_channel_open() {
        let mut deps = mock_dependencies();
        let env = mock_env();
        let (payer, merchant, sk) = setup(deps.as_mut(), &env);
        let c = load(deps.as_ref()).unwrap();
        let msg = voucher(&c, &env, &sk, 5);
        let actor = message_info(&merchant, &[]);
        deps.querier
            .bank
            .update_balance(&env.contract.address, vec![coin(99, DENOM)]);
        assert!(execute(deps.as_mut(), env.clone(), actor.clone(), msg.clone()).is_err());
        deps.querier
            .bank
            .update_balance(&env.contract.address, vec![coin(100, DENOM)]);
        let mut other = env.clone();
        other.contract.address = deps.api.addr_make("different instance");
        let mut changed = c.clone();
        changed.terms.price = 2;
        for invalid in [
            voucher(&c, &env, &sk, 0),
            voucher(&c, &env, &sk, 11),
            voucher(&c, &other, &sk, 5),
            voucher(&changed, &env, &sk, 5),
            voucher(&c, &env, &SigningKey::from([1; 32]), 5),
            ExecuteMsg::Refund {},
        ] {
            assert!(execute(deps.as_mut(), env.clone(), actor.clone(), invalid).is_err());
        }
        assert!(execute(deps.as_mut(), env, message_info(&payer, &[]), msg).is_err());
        assert_eq!(load(deps.as_ref()).unwrap(), c);
    }

    #[test]
    fn expiry_returns_all_to_payer_even_if_called_by_merchant() {
        let mut deps = mock_dependencies();
        let mut env = mock_env();
        let (payer, merchant, sk) = setup(deps.as_mut(), &env);
        let c = load(deps.as_ref()).unwrap();
        deps.querier
            .bank
            .update_balance(&env.contract.address, vec![coin(100, DENOM)]);
        let actor = message_info(&merchant, &[]);
        env.block.height = c.terms.expires;
        assert!(execute(
            deps.as_mut(),
            env.clone(),
            actor.clone(),
            voucher(&c, &env, &sk, 5)
        )
        .is_err());
        let res = execute(
            deps.as_mut(),
            env.clone(),
            actor.clone(),
            ExecuteMsg::Refund {},
        )
        .unwrap();
        assert_eq!(res.messages.len(), 1);
        assert_eq!(
            res.messages[0].msg,
            CosmosMsg::Bank(BankMsg::Send {
                to_address: payer.to_string(),
                amount: vec![coin(100, DENOM)]
            })
        );
        assert!(execute(deps.as_mut(), env, actor, ExecuteMsg::Refund {}).is_err());
    }
}
