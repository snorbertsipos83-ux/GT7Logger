// gt7rp – saját, minimális Remote Play kapcsolat a GT7 robotpilótához.
// A nyílt forrású chiaki-ng könyvtárra épül. Csak kontrollert küld, képet és hangot nem kér.
// Nem tárol és nem küld semmilyen PSN-jelszót vagy -kulcsot: a párosításhoz csak a
// fiókazonosító (account ID) és a PS5-ön megjelenő PIN kell.
#include <chiaki/common.h>
#include <chiaki/controller.h>
#include <chiaki/log.h>
#include <chiaki/regist.h>
#include <chiaki/session.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#define API __declspec(dllexport)
static void sleep_ms(int ms) { Sleep(ms); }
#else
#include <unistd.h>
#define API __attribute__((visibility("default")))
static void sleep_ms(int ms) { usleep(ms * 1000); }
#endif

static ChiakiLog g_log;
static int g_init = 0;
static char g_last_log[512];

static void log_cb(ChiakiLogLevel level, const char *msg, void *user)
{
	(void)user;
	if(level & (CHIAKI_LOG_ERROR | CHIAKI_LOG_WARNING | CHIAKI_LOG_INFO))
	{
		fprintf(stderr, "[rp] %s\n", msg);
		snprintf(g_last_log, sizeof(g_last_log), "%s", msg);
	}
}

static int ensure_init(void)
{
	if(g_init)
		return 0;
	if(chiaki_lib_init() != CHIAKI_ERR_SUCCESS)
		return -1;
	chiaki_log_init(&g_log, CHIAKI_LOG_ERROR | CHIAKI_LOG_WARNING | CHIAKI_LOG_INFO, log_cb, NULL);
	g_init = 1;
	return 0;
}

API const char *gt7rp_last_log(void) { return g_last_log; }

/* ---------------------------------------------------------------- párosítás */

typedef struct
{
	ChiakiRegist regist;
	volatile int done;
	volatile int ok;
	ChiakiRegisteredHost host;
} RegState;

static void regist_cb(ChiakiRegistEvent *event, void *user)
{
	RegState *s = user;
	if(event->type == CHIAKI_REGIST_EVENT_TYPE_FINISHED_SUCCESS && event->registered_host)
	{
		s->host = *event->registered_host;
		s->ok = 1;
	}
	s->done = 1;
}

/** 0 = siker; a kimenet: regist_key (16 bájt) és morning (16 bájt). */
API int gt7rp_register(const char *host, const uint8_t *account_id8, uint32_t pin,
	char *regist_key_out16, uint8_t *morning_out16)
{
	if(ensure_init() != 0)
		return -10;
	RegState *s = calloc(1, sizeof(RegState));
	if(!s)
		return -11;
	ChiakiRegistInfo info;
	memset(&info, 0, sizeof(info));
	info.target = CHIAKI_TARGET_PS5_1;
	info.host = host;
	info.broadcast = false;
	info.psn_online_id = NULL;
	memcpy(info.psn_account_id, account_id8, CHIAKI_PSN_ACCOUNT_ID_SIZE);
	info.pin = pin;
	info.console_pin = 0;
	info.holepunch_info = NULL;
	info.rudp = NULL;
	if(chiaki_regist_start(&s->regist, &g_log, &info, regist_cb, s) != CHIAKI_ERR_SUCCESS)
	{
		free(s);
		return -12;
	}
	for(int i = 0; i < 600 && !s->done; i++)
		sleep_ms(100);
	if(!s->done)
		chiaki_regist_stop(&s->regist);
	chiaki_regist_fini(&s->regist);
	int ok = s->ok;
	if(ok)
	{
		memcpy(regist_key_out16, s->host.rp_regist_key, CHIAKI_SESSION_AUTH_SIZE);
		memcpy(morning_out16, s->host.rp_key, 0x10);
	}
	free(s);
	return ok ? 0 : -1;
}

/* ---------------------------------------------------------------- munkamenet */

typedef struct
{
	ChiakiSession session;
	volatile int connected;
	volatile int quit;
	char quit_reason[256];
	char host[256];
} Sess;

static void event_cb(ChiakiEvent *event, void *user)
{
	Sess *s = user;
	switch(event->type)
	{
		case CHIAKI_EVENT_CONNECTED:
			s->connected = 1;
			break;
		case CHIAKI_EVENT_QUIT:
			snprintf(s->quit_reason, sizeof(s->quit_reason), "%s",
				chiaki_quit_reason_string(event->quit.reason));
			s->quit = 1;
			break;
		default:
			break;
	}
}

API void *gt7rp_connect(const char *host, const char *regist_key16, const uint8_t *morning16,
	const uint8_t *account_id8)
{
	if(ensure_init() != 0)
		return NULL;
	Sess *s = calloc(1, sizeof(Sess));
	if(!s)
		return NULL;
	snprintf(s->host, sizeof(s->host), "%s", host);
	ChiakiConnectInfo ci;
	memset(&ci, 0, sizeof(ci));
	ci.ps5 = true;
	ci.host = s->host;
	memcpy(ci.regist_key, regist_key16, CHIAKI_SESSION_AUTH_SIZE);
	memcpy(ci.morning, morning16, 0x10);
	chiaki_connect_video_profile_preset(&ci.video_profile, CHIAKI_VIDEO_RESOLUTION_PRESET_360p, CHIAKI_VIDEO_FPS_PRESET_30);
	ci.video_profile_auto_downgrade = true;
	ci.enable_keyboard = false;
	ci.enable_dualsense = false;
	ci.audio_video_disabled = CHIAKI_AUDIO_VIDEO_DISABLED;
	ci.auto_regist = false;
	ci.packet_loss_max = 0.05;
	ci.enable_idr_on_fec_failure = false;
	memcpy(ci.psn_account_id, account_id8, CHIAKI_PSN_ACCOUNT_ID_SIZE);
	if(chiaki_session_init(&s->session, &ci, &g_log) != CHIAKI_ERR_SUCCESS)
	{
		free(s);
		return NULL;
	}
	chiaki_session_set_event_cb(&s->session, event_cb, s);
	if(chiaki_session_start(&s->session) != CHIAKI_ERR_SUCCESS)
	{
		chiaki_session_fini(&s->session);
		free(s);
		return NULL;
	}
	return s;
}

/** 1 = csatlakozva, 0 = csatlakozik, -1 = megszakadt (ok: gt7rp_quit_reason). */
API int gt7rp_status(void *h)
{
	Sess *s = h;
	if(!s)
		return -1;
	if(s->quit)
		return -1;
	return s->connected ? 1 : 0;
}

API const char *gt7rp_quit_reason(void *h)
{
	Sess *s = h;
	return s ? s->quit_reason : "";
}

API int gt7rp_set_controller(void *h, uint32_t buttons, uint8_t l2, uint8_t r2,
	int16_t lx, int16_t ly, int16_t rx, int16_t ry)
{
	Sess *s = h;
	if(!s || !s->connected || s->quit)
		return -1;
	ChiakiControllerState st;
	chiaki_controller_state_set_idle(&st);
	st.buttons = buttons;
	st.l2_state = l2;
	st.r2_state = r2;
	st.left_x = lx;
	st.left_y = ly;
	st.right_x = rx;
	st.right_y = ry;
	return chiaki_session_set_controller_state(&s->session, &st) == CHIAKI_ERR_SUCCESS ? 0 : -1;
}

API void gt7rp_close(void *h)
{
	Sess *s = h;
	if(!s)
		return;
	ChiakiControllerState st;
	chiaki_controller_state_set_idle(&st);
	if(s->connected && !s->quit)
		chiaki_session_set_controller_state(&s->session, &st);
	chiaki_session_stop(&s->session);
	chiaki_session_join(&s->session);
	chiaki_session_fini(&s->session);
	free(s);
}
