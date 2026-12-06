"""API Client for Suez Eau — portail « Tout sur mon eau » (www.toutsurmoneau.fr).

Cette intégration ne gère que les **compteurs d'eau communicants** (télérelève)
de Suez.

Le portail de Suez est une application web (Symfony + SPA React) servie par :

    https://www.toutsurmoneau.fr

Flux de connexion (identique à celui de la SPA) :
    1. GET  /mon-compte-en-ligne/je-me-connecte
         -> la page embarque « window.tsme_data » (JSON échappé) contenant le
            jeton CSRF (csrfToken) et la config Turnstile (turnstile.enable /
            turnstile.siteKey). Des cookies de session (TSMEStickyLB...) sont posés.
    2. POST /mon-compte-en-ligne/je-me-connecte (formulaire url-encoded) :
         tsme_user_login[_username], tsme_user_login[_password],
         _csrf_token, tsme_user_login[_target_path]
       -> 302 vers /mon-compte-en-ligne en cas de succès (cookie de session posé).
       La SPA ajoute « g-recaptcha-response » + « captcha_enabled=true » quand le
       Turnstile est actif ; côté serveur le captcha n'est exigé que
       ponctuellement (IP/appareil inconnu) — sans jeton Turnstile, le login
       fonctionne sinon.

API JSON (session cookie + en-têtes navigateur : Referer, Origin,
X-Requested-With) :
    GET /public-api/user/donnees-contrats
        -> contrats du compte (référence client « fullRef », adresse, isCurrentContract)
    GET /public-api/user/contracts
        -> contrats (name, reference, addr_served)
    GET /public-api/cel-consumption/meters-list
        -> compteurs du compte : idPDS, idSite, matriculeCompteur, fluide (« EAUF »),
           adresse de desserte, codeEquipement (« TR » = télérelève)
    GET /public-api/cel-consumption/get-price?refClient=<ref>
        -> tarif réel (€/m³) : content.price
    GET /public-api/cel-consumption/telemetry?id_PDS=<pds>&mode=daily|monthly&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
        -> content.measures : liste de {date, index (m³, cumul), volume (m³, période),
           numberOfDays (monthly)}
       Plage max. constatée : ~90 jours en « daily », 24+ mois en « monthly ».
"""

import datetime
import json
import logging
import re

from aiohttp import ClientSession

_LOGGER = logging.getLogger(__name__)

# --- Portail Suez « Tout sur mon eau » ---
BASE_URL = "https://www.toutsurmoneau.fr"
LOGIN_PAGE = f"{BASE_URL}/mon-compte-en-ligne/je-me-connecte"
ACCOUNT_PAGE = f"{BASE_URL}/mon-compte-en-ligne/historique-de-consommation"
API_PREFIX = "/public-api"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

# fenêtres de relevés demandées au portail
DAILY_DAYS = 90
MONTHLY_MONTHS = 24


class AuthenticationFailedException(Exception):
    """Raised when authentication fails."""


class CaptchaRequiredException(AuthenticationFailedException):
    """Raised when the portal demands a Turnstile captcha (new device/IP)."""


def _parse_iso_date(text: str) -> datetime.datetime | None:
    """Parse une date ISO ('2026-11-01T06:00:00.000+01:00') ou 'YYYY-MM-DD HH:MM:SS'."""
    if not text:
        return None
    try:
        return datetime.datetime.fromisoformat(text)
    except ValueError:
        pass
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


class SuezEauClient:
    """Async API client for the Suez customer portal (www.toutsurmoneau.fr)."""

    def __init__(
        self,
        session: ClientSession,
        email: str,
        password: str,
        price_m3: float = 4.0,
        ref_client: str = None,
        pds_id: str = None,
        customer_name: str = None,
    ):
        self.session = session
        self.email = email
        self.password = password
        self.price_m3 = price_m3
        # méta du compteur / contrat découverts à l'authentification
        self.ref_client = ref_client
        self.pds_id = pds_id
        self.customer_name = customer_name or email
        self.meter_matricule = None
        self.meter_fluide = None
        self.site_address = None
        self.contract_name = None
        self.real_price_m3 = None
        self.turnstile_enabled = False
        self._authenticated = False

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------
    def _headers(self, api: bool = False) -> dict:
        h = {
            "User-Agent": USER_AGENT,
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        if api:
            h.update({
                "Accept": "application/json, text/plain, */*",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": ACCOUNT_PAGE,
                "Origin": BASE_URL,
            })
        else:
            h.update({
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": BASE_URL + "/",
            })
        return h

    @staticmethod
    def _parse_tsme(html: str) -> dict:
        """Extrait l'objet window.tsme_data embarqué dans une page du portail."""
        m = re.search(r'window\.tsme_data = JSON\.parse\("(.*?)"\)\s*;', html, re.S)
        if not m:
            return {}
        raw = m.group(1).encode().decode("unicode_escape")
        try:
            return json.loads(raw)
        except ValueError:
            return {}

    # ------------------------------------------------------------------
    # Authentification (formulaire Symfony + cookie de session)
    # ------------------------------------------------------------------
    async def authenticate(self) -> None:
        """Login complet Suez : page de login (CSRF + cookies) -> POST formulaire."""
        async with self.session.get(LOGIN_PAGE, headers=self._headers()) as resp:
            if resp.status != 200:
                raise AuthenticationFailedException(
                    f"Portail Suez inaccessible (HTTP {resp.status})"
                )
            html = await resp.text()

        tsme = self._parse_tsme(html)
        csrf = tsme.get("csrfToken")
        turnstile = tsme.get("turnstile") or {}
        self.turnstile_enabled = bool(turnstile.get("enable"))
        if not csrf:
            raise AuthenticationFailedException("Jeton CSRF introuvable sur la page de connexion Suez")

        form = {
            "tsme_user_login[_username]": self.email.strip(),
            "tsme_user_login[_password]": self.password,
            "_csrf_token": csrf,
            "tsme_user_login[_target_path]": "/mon-compte-en-ligne",
        }
        async with self.session.post(
            LOGIN_PAGE,
            data=form,
            headers={
                **self._headers(),
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": BASE_URL,
                "Referer": LOGIN_PAGE,
            },
            allow_redirects=False,
        ) as resp:
            location = resp.headers.get("Location", "")
            body = await resp.text() if resp.status == 200 else ""

        # Succès : redirection 302 vers la cible (pas retour à la page de login)
        if resp.status in (301, 302, 303, 307, 308) and location.rstrip("/").endswith("mon-compte-en-ligne"):
            self._authenticated = True
            await self._discover_account()
            return

        # Échec : distinguer identifiants invalides / captcha exigé
        blob = (body or "") + " " + location
        low = blob.lower()
        if "captcha" in low or "turnstile" in low or "g-recaptcha" in low:
            raise CaptchaRequiredException(
                "Le portail Suez exige un captcha Turnstile pour ce nouvel appareil/IP. "
                "Connectez-vous une fois manuellement depuis un navigateur pour valider "
                "l'appareil, puis réessayez."
            )
        raise AuthenticationFailedException(
            "Identifiants Suez invalides (email ou mot de passe incorrect)"
        )

    async def ensure_authenticated(self) -> None:
        """Re-authentifie si nécéssaire."""
        if not self._authenticated:
            await self.authenticate()

    # ------------------------------------------------------------------
    # API JSON authentifiée (avec re-authentification sur 401/403)
    # ------------------------------------------------------------------
    @staticmethod
    def _is_login_redirect(resp) -> bool:
        """True si la réponse est une redirection vers la page de connexion."""
        if resp.status not in (301, 302, 303, 307, 308):
            return False
        location = resp.headers.get("Location", "")
        return "je-me-connecte" in location

    async def _api_get(self, path: str, params: dict = None):
        await self.ensure_authenticated()
        url = f"{BASE_URL}{API_PREFIX}{path}"
        for attempt in range(2):
            # allow_redirects=False : une session expirée se traduit par une 302
            # vers la page de login ; en suivant la redirection on recevrait un
            # HTTP 200 en text/html et resp.json() échouerait (ContentTypeError).
            async with self.session.get(
                url, params=params, headers=self._headers(api=True), allow_redirects=False
            ) as resp:
                if resp.status in (401, 403) or self._is_login_redirect(resp):
                    if attempt == 0:
                        _LOGGER.debug(
                            "Session Suez expirée (HTTP %s), re-authentification", resp.status
                        )
                        self._authenticated = False
                        await self.authenticate()
                        continue
                    raise AuthenticationFailedException(
                        f"Session Suez toujours refusée après re-authentification (HTTP {resp.status})"
                    )
                if resp.status != 200:
                    body = await resp.text(errors="replace")
                    raise RuntimeError(f"GET {path} failed (HTTP {resp.status}): {body[:200]}")
                if resp.content_type != "application/json":
                    body = await resp.text(errors="replace")
                    raise RuntimeError(
                        f"GET {path} a renvoyé '{resp.content_type}' au lieu de JSON: {body[:200]}"
                    )
                return await resp.json()
        raise AuthenticationFailedException("Re-authentification Suez sans effet")

    # ------------------------------------------------------------------
    # Découverte du compte : contrat, compteur (PDS), tarif
    # ------------------------------------------------------------------
    async def _discover_account(self) -> None:
        """Découvre la référence client, le compteur d'eau (PDS) et le tarif réel."""
        contrats = await self._api_get("/user/donnees-contrats")
        contrat = None
        for c in contrats or []:
            if c.get("isCurrentContract"):
                contrat = c
                break
        if contrat is None and contrats:
            contrat = contrats[0]
        if not contrat:
            raise AuthenticationFailedException("Aucun contrat sur ce compte Suez")
        self.ref_client = str(contrat.get("fullRef") or contrat.get("reference") or "")
        self.contract_name = contrat.get("name")
        if not self.site_address:
            self.site_address = contrat.get("addrServed") or contrat.get("addr_served")

        meters = await self._api_get("/cel-consumption/meters-list")
        content = (meters or {}).get("content") or {}
        for client_ref in content.get("clientCompteursPro") or []:
            if self.ref_client and client_ref.get("reference") != self.ref_client:
                continue
            compteurs = client_ref.get("compteursPro") or []
            if not compteurs:
                continue
            pds = compteurs[0]
            self.pds_id = str(pds.get("idPDS") or "")
            self.meter_matricule = pds.get("matriculeCompteur")
            self.meter_fluide = pds.get("fluide")
            self.site_address = pds.get("adresseDesserte") or self.site_address
            break
        if not self.pds_id:
            raise AuthenticationFailedException("Aucun compteur trouvé sur ce compte Suez")

        # Tarif réel (€/m³) si disponible
        try:
            price = await self._api_get("/cel-consumption/get-price", params={"refClient": self.ref_client})
            content = (price or {}).get("content") or {}
            if content.get("price"):
                self.real_price_m3 = float(content["price"])
        except Exception as err:
            _LOGGER.debug("Tarif Suez indisponible: %s", err)

    # ------------------------------------------------------------------
    # Télémétrie (relevés du compteur d'eau)
    # ------------------------------------------------------------------
    async def _fetch_telemetry(self, mode: str, start: datetime.date, end: datetime.date) -> list:
        """Retourne content.measures de l'endpoint telemetry, trié chronologiquement."""
        data = await self._api_get(
            "/cel-consumption/telemetry",
            params={
                "id_PDS": self.pds_id,
                "mode": mode,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            },
        )
        measures = ((data or {}).get("content") or {}).get("measures") or []
        _LOGGER.debug(
            "Telemetry %s %s -> %s : %d mesures brutes, exemple: %s",
            mode, start, end, len(measures),
            json.dumps(measures[:2], ensure_ascii=False, default=str)[:600],
        )
        rows = []
        for m in measures:
            day = _parse_iso_date(m.get("date"))
            if day is None:
                continue
            rows.append({
                "date": day,
                "index": m.get("index"),
                "volume": m.get("volume"),
                "numberOfDays": m.get("numberOfDays"),
            })
        rows.sort(key=lambda r: r["date"])
        return rows

    # ------------------------------------------------------------------
    # Données agrégées (mapping consommé par sensor.py)
    # ------------------------------------------------------------------
    async def async_get_data(self) -> dict:
        """Récupère la télémétrie journalière/mensuelle et la mappe pour les capteurs."""
        await self.ensure_authenticated()

        now = datetime.datetime.now(datetime.timezone.utc)
        today = now.date()
        daily_start = today - datetime.timedelta(days=DAILY_DAYS)
        monthly_start = (today.replace(day=1) - datetime.timedelta(days=MONTHLY_MONTHS * 31)).replace(day=1)

        daily = await self._fetch_telemetry("daily", daily_start, today)
        monthly = await self._fetch_telemetry("monthly", monthly_start, today)

        price = self.real_price_m3 or self.price_m3

        # --- Index (cumul compteur, m³) : relevé daily si dispo, sinon dernier index mensuel ---
        index_rows = []
        index_source = daily if any(r["index"] is not None for r in daily) else monthly
        for r in index_source:
            if r["index"] is not None:
                index_rows.append({
                    "date": r["date"].isoformat(),
                    "type": "REEL",
                    "volumeIndex": round(float(r["index"]), 3),
                    "index": round(float(r["index"]), 3),
                })

        # --- Consommations journalières (m³) ---
        daily_rows = []
        for r in daily:
            if r["volume"] is not None:
                vol = round(float(r["volume"]), 3)
                daily_rows.append({
                    "period": {"startTime": r["date"].isoformat()},
                    "waterMeter": {"total": vol},
                    "cost": {"total": round(vol * price, 4)},
                    "nature": "REEL",
                    "status": "OK",
                })

        # --- Consommations mensuelles (m³) ---
        history = []
        for r in monthly:
            history.append({
                "annee": r["date"].year,
                "mois": r["date"].month,
                "volume": round(float(r["volume"] or 0.0), 3),
                "index": round(float(r["index"]), 3) if r["index"] is not None else None,
            })
        month_key = (now.year, now.month)
        month_m3 = next((h["volume"] for h in history if (h["annee"], h["mois"]) == month_key), 0.0)
        monthly_item = {
            "waterMeter": {"total": round(month_m3, 3)},
            "cost": {"total": round(month_m3 * price, 2)},
            "mois": now.month,
            "annee": now.year,
        }

        # --- Estimation fin de mois (moyenne des 3 derniers mois complets) ---
        complete_months = [h["volume"] for h in history if (h["annee"], h["mois"]) < month_key]
        last3 = complete_months[-3:] if complete_months else []
        avg_month = sum(last3) / len(last3) if last3 else month_m3
        days_in_month = (now.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        days_left = max((days_in_month - now).days, 0)
        day_of_month = now.day
        avg_day = (month_m3 / day_of_month) if day_of_month > 0 and month_m3 else (avg_month / 30.0)
        forecast_m3 = month_m3 + avg_day * days_left
        forecast = {
            "volume": round(forecast_m3, 3),
            "cost": round(forecast_m3 * price, 2),
        }

        # --- Assemblage du mapping (eau uniquement) ---
        data: dict = {}
        data["water_indexes"] = {"indexes": index_rows}
        data["water_daily"] = {"consumptions": daily_rows}
        data["water_monthly"] = {"consumptions": [monthly_item]}
        data["water_history"] = history
        data["daily"] = data["water_daily"]
        data["monthly"] = data["water_monthly"]
        data["forecast"] = forecast
        data["price_m3"] = price
        data["last_releve"] = daily[-1]["date"].isoformat() if daily else None
        data["account_summary"] = self.get_account_summary()
        return data

    # ------------------------------------------------------------------
    # Résumé de compte
    # ------------------------------------------------------------------
    def get_account_summary(self) -> dict:
        ref = re.sub(r"[^0-9]", "", str(self.ref_client)) if self.ref_client else ""
        return {
            "customer_name": self.customer_name or self.email,
            "email": self.email,
            "ref_client": ref,
            "pdl": ref,
            "address": self.site_address or "Non renseignée",
            "meter_type": "EAU",
            "meter_matricule": self.meter_matricule or "",
            "meter_fluide": self.meter_fluide or "",
            "tariff": self.contract_name or "",
            "has_water": True,
            "pds_id": str(self.pds_id or ""),
            "price_m3": self.real_price_m3 or self.price_m3,
        }

    def get_entry_title(self) -> str:
        info = self.get_account_summary()
        name = info["customer_name"]
        ref = info["pdl"]
        if ref:
            return f"Suez Eau - {name} (Eau {ref})"
        return f"Suez Eau ({self.email})"
