/* MLV2 action. Validate the camera library without requesting an image,
 * sending IPC, or using a file on the camera. Results use Mods row status. */
#include "../mlv2/mlv2_sys.h"
#include "mwf_check_ids.h"
typedef uint32_t U;
struct binding { U addr, hash; };
extern const struct binding mwf_check_table[] __attribute__((visibility("hidden")));
extern volatile U __smod_bss[] __attribute__((visibility("hidden")));

static void status(const char *s) {
    volatile char *text=(volatile char *)(__smod_bss+1);
    __smod_bss[0]=0;
    unsigned i=0;
    while (s[i] && i<15) { text[i]=s[i]; ++i; }
    text[i]=0;
    __smod_bss[0]=0x46534c31u;
}

void mwf_check(int on) {
    if (!on) return;
    status("Checking");
    for (U i=0;i<MWF_COUNT;i++) {
        const struct binding *b=&mwf_check_table[i];
        if (!(b->addr&1u) || ml_fnv1a((const uint8_t *)(b->addr&~1u),8)!=b->hash) {
            status("MWF mismatch");
            return;
        }
    }
    /* Only the four read-only scalar/struct accessors run. Local test values
     * match the dumped build's data layout. No ObjMsg or event is submitted. */
    typedef U (*read_word)(const U *);
    typedef const void *(*read_value)(const U *);
    const U a[2]={0x4321,0}, b[2]={0xfffffff9u,0};
    const U v[4]={(U)a,0,sizeof(a),0};
    if (((read_word)mwf_check_table[MWF_UINT].addr)(a)!=a[0] ||
        ((read_word)mwf_check_table[MWF_INT].addr)(b)!=b[0] ||
        ((read_word)mwf_check_table[MWF_BYTES].addr)(v)!=sizeof(a) ||
        ((read_value)mwf_check_table[MWF_VALUE].addr)(v)!=a) {
        status("Accessor fail");
        return;
    }
    status("MWF 19/19");
}
