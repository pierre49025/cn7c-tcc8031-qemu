/*
 * Telechips TCC8031 AVN SoC board emulation
 *
 * Emulates a minimal Telechips TCC8031 (tcc8030_evb) board enough to boot
 * the main Cortex-A53 Linux 4.14.65-tcc kernel from the HM-GEN5W firmware.
 *
 * This is a research-oriented machine model targeting the TCC803x platform
 * used in the Hyundai Elantra CN7 (BH-CN T3103C) head unit.  It wires up:
 *   - RAM at 0x20000000 (2 GiB), matching the kernel's PHYS_OFFSET
 *   - ARM GIC-400 (GICv2) at 0x17301000 (dist) / 0x17302000 (cpu)
 *   - PL011 UART at 0x16600000 (console, ttyAMA0), SPI 88
 *   - ARMv8 generic timer PPIs
 *
 * This code is licensed under the GPL, version 2 or later.
 * See the file `COPYING' in the top level directory.
 */

#include "qemu/osdep.h"
#include "qapi/error.h"
#include "qemu/error-report.h"
#include "qemu/units.h"
#include "hw/core/boards.h"
#include "hw/core/qdev-properties.h"
#include "hw/arm/boot.h"
#include "hw/arm/bsa.h"
#include "hw/char/pl011.h"
#include "hw/intc/arm_gic.h"
#include "hw/sd/sdhci.h"
#include "hw/sd/sd.h"
#include "target/arm/cpu.h"
#include "target/arm/gtimer.h"
#include "system/system.h"
#include "system/address-spaces.h"
#include "system/blockdev.h"
#include "system/memory.h"
#include "system/qtest.h"
#include "hw/core/cpu.h"
#include "hw/core/irq.h"
#include "qemu/timer.h"

#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#endif

#define TCC8031_RAM_BASE      0x20000000ULL
#define TCC8031_RAM_SIZE      (2 * GiB)

/* Actual guest RAM size, taken from machine->ram_size at init.  The board
 * model used to hard-code TCC8031_RAM_SIZE everywhere, which silently
 * rejected any access above 2 GiB once the guest ran with -m 3072/3584
 * (mali_guest_read) and truncated the RAM dump.  Keep the macro as the
 * default and use this variable for bounds checks. */
static uint64_t tcc8031_ram_size = TCC8031_RAM_SIZE;

#define TCC8031_GIC_DIST_BASE 0x17301000ULL
#define TCC8031_GIC_CPU_BASE  0x17302000ULL

#define TCC8031_UART0_BASE    0x16600000ULL
#define TCC8031_UART0_IRQ     88          /* SPI 88, matches dtb interrupts=<0 56 4> */

/* eMMC controller (sdhc0) */
#define TCC8031_EMMC_BASE     0x16440000ULL
#define TCC8031_EMMC_IRQ      74          /* SPI 0x4a=74, matches dtb interrupts=<0 74 4> */

/* Mali GPU interrupts: dtb gpu0 declares interrupts <0 0x80 4 0 0x81 4 0 0x82 4>
 * i.e. SPI 128/129/130, names "JOB","MMU","GPU".  NOTE: these are SPI numbers
 * (qdev_get_gpio_in(gic, N) takes the 0-based SPI index, and gic_set_irq adds
 * GIC_INTERNAL=32 internally). */
#define TCC8031_MALI_IRQ_JOB   128
#define TCC8031_MALI_IRQ_MMU   129
#define TCC8031_MALI_IRQ_GPU   130

/* Telechips sdhci has a second PHY/clock register block the sdhci-tcc driver
 * reads during probe (the dtb reg has three segments).  Map a dummy read-only
 * region there so reads return 0 instead of 0xffffffff. */
#define TCC8031_EMMC_PHY_BASE 0x16470000ULL
#define TCC8031_EMMC_PHY_SIZE 0x1000

/* Clock controller (CKC).  The sdhci-tcc driver reads the system/version via
 * the CKC clock block, and tcc_init_timer already reports clk_rate=0xffffffff
 * because CKC is unmapped.  Map a dummy region returning 0 so clock/version
 * reads don't read back all-ones. */
#define TCC8031_CKC_BASE      0x14000000ULL
#define TCC8031_CKC_SIZE      0x200000

/* Full CKC reg layout from dtb (ckc@14000000, 13 segments).  The version /
 * clock-frequency register the sdhci-tcc driver probes lives in one of these
 * segments (likely 0x16494400 or 0x13500000), NOT the 0x14000000 main block.
 * We map every segment as RAM (reads return 0) and, with CKC_LOG_READS on,
 * log each read to pinpoint the exact address. */
#define TCC8031_CKC_LOGGING   0
static const struct { uint64_t base; uint64_t size; } tcc8031_ckc_segs[] = {
    { 0x14000000ULL, 0x1a8     },
    { 0x14400000ULL, 0x114     },
    { 0x13500000ULL, 0x18      },
    { 0x12380000ULL, 0x08      },
    { 0x10010000ULL, 0x08      },
    { 0x16051000ULL, 0x18      },
    { 0x16494400ULL, 0x08      },
    { 0x15100000ULL, 0x200000  },
    { 0x11da0000ULL, 0x08      },
    { 0x17000000ULL, 0x300000  },
    { 0x10000000ULL, 0x10      },
    { 0x1a000000ULL, 0x10      },
    { 0x13540000ULL, 0x10      },
};

#define TCC8031_NUM_IRQS      256         /* GIC-400: 256 external IRQ lines */
#define TCC8031_NUM_CPUS      4

#define TYPE_TCC8031_MACHINE MACHINE_TYPE_NAME("tcc8031")
OBJECT_DECLARE_SIMPLE_TYPE(TCC8031MachineState, TCC8031_MACHINE)

struct TCC8031MachineState {
    MachineState parent;
    DeviceState *gic;
    struct arm_boot_info bootinfo;
};

/* Optional debounce/delay on the eMMC IRQ line.  The sdhci-tcc driver handles
 * every command/transfer completion in IRQ context with CPSR.I=1 and a bounded
 * NORINTSTS polling loop; back-to-back completions can starve the arch timer
 * PPI (observed GICD_ISPENDR0=0x40000000 with no handler entry), freezing
 * jiffies/hrtimers.  Inserting a small virtual-time gap between IRQ edges
 * gives the CPU an IRQ-enabled window to service the timer. */
typedef struct TCC8031DelayedIrq {
    QEMUTimer *timer;
    qemu_irq out;
    int level;
    int64_t delay_ns;
} TCC8031DelayedIrq;

static void tcc8031_delayed_irq_cb(void *opaque)
{
    TCC8031DelayedIrq *d = opaque;
    qemu_set_irq(d->out, d->level);
}

static void tcc8031_delayed_irq_set(void *opaque, int n, int level)
{
    TCC8031DelayedIrq *d = opaque;
    d->level = level;
    timer_mod(d->timer, qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + d->delay_ns);
}

static qemu_irq tcc8031_delayed_irq_new(qemu_irq out, int64_t delay_ns)
{
    TCC8031DelayedIrq *d = g_new0(TCC8031DelayedIrq, 1);
    d->out = out;
    d->delay_ns = delay_ns;
    d->timer = timer_new_ns(QEMU_CLOCK_VIRTUAL, tcc8031_delayed_irq_cb, d);
    return qemu_allocate_irq(tcc8031_delayed_irq_set, d, 0);
}

/* Experimental GIC active-state watchdog.  Under some TCG/WFI timings the
 * arch-timer PPI (IRQ 30) is left active in the GIC while the CPU is back in
 * cpu_do_idle() with CPSR.I=1; running priority stays at 0xa0 and no further
 * IRQ (including the timer) can ever be delivered.  Detect that exact state
 * and complete the stale IRQ via GICC_EOIR.  Enabled only with
 * TCC8031_GIC_WATCHDOG=1. */
static QEMUTimer *tcc8031_gic_wd_timer;

static void tcc8031_gic_watchdog(void *opaque)
{
    QEMUTimer *t = opaque ? opaque : tcc8031_gic_wd_timer;
    CPUState *cs = qemu_get_cpu(0);
    uint32_t active0 = 0, rpr = 0, pend0 = 0;

    if (cs) {
        address_space_read(&address_space_memory, TCC8031_GIC_DIST_BASE + 0x1300,
                           MEMTXATTRS_UNSPECIFIED, &active0, sizeof(active0));
        address_space_read(&address_space_memory, TCC8031_GIC_DIST_BASE + 0x1200,
                           MEMTXATTRS_UNSPECIFIED, &pend0, sizeof(pend0));
        address_space_read(&address_space_memory, TCC8031_GIC_CPU_BASE + 0x14,
                           MEMTXATTRS_UNSPECIFIED, &rpr, sizeof(rpr));
        active0 = le32_to_cpu(active0);
        pend0 = le32_to_cpu(pend0);
        rpr = le32_to_cpu(rpr);
        uint64_t pc = cs->cc->get_pc(cs);
        uint32_t cpsr = cpsr_read(&ARM_CPU(cs)->env);
        static unsigned wd_hits, wd_ticks;
        if (++wd_ticks % 50 == 0 && wd_ticks < 2000) {
            fprintf(stderr, "[tcc8031] GIC tick active0=0x%x pend0=0x%x rpr=0x%x "
                    "pc=0x%" PRIx64 " cpsr=0x%x\n", active0, pend0, rpr, pc, cpsr);
        }
        if ((pend0 & (1U << 30)) && rpr == 0xa0 && (cpsr & CPSR_I) &&
            pc >= 0xc0210000ULL && pc <= 0xc0230000ULL && wd_hits < 30) {
            uint32_t eoir = cpu_to_le32(30);
            address_space_write(&address_space_memory,
                                TCC8031_GIC_CPU_BASE + 0x10,
                                MEMTXATTRS_UNSPECIFIED, &eoir, sizeof(eoir));
            fprintf(stderr, "[tcc8031] GIC watchdog: EOIR 30 (pend0=0x%x rpr=0x%x "
                    "pc=0x%" PRIx64 ") hit=%u\n", pend0, rpr, pc, wd_hits);
            wd_hits++;
        }
    }
    timer_mod(t, qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + 20 * 1000000ULL);
}

/* CKC/peripheral read callback: return 0 (RAM-like, unprogrammed clock/version
 * registers).  An optional read log (TCC8031_CKC_LOGGING) prints the absolute
 * address so we can observe which private registers the drivers probe. */
static uint64_t tcc8031_ckc_read(void *opaque, hwaddr addr, unsigned size)
{
#if TCC8031_CKC_LOGGING
    uint64_t base = (uintptr_t)opaque;
    fprintf(stderr, "[periph] READ abs=0x%08" PRIx64 " off=0x%03" HWADDR_PRIx
            " size=%u\n", base + addr, addr, size);
#else
    (void)opaque;
    (void)addr;
    (void)size;
#endif
    return 0;
}

static void tcc8031_ckc_write(void *opaque, hwaddr addr, uint64_t val,
                              unsigned size)
{
#if TCC8031_CKC_LOGGING
    uint64_t base = (uintptr_t)opaque;
    fprintf(stderr, "[periph] WRITE abs=0x%08" PRIx64 " off=0x%03" HWADDR_PRIx
            " size=%u val=0x%08" PRIx64 "\n", base + addr, addr, size, val);
#else
    (void)opaque;
    (void)addr;
    (void)val;
    (void)size;
#endif
}

static const MemoryRegionOps tcc8031_ckc_ops = {
    .read = tcc8031_ckc_read,
    .write = tcc8031_ckc_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

/* dwc_otg (Synopsys DesignWare USB 2.0 OTG, telechips,dwc_otg @ 0x11980000).
 *
 * The kernel's dwc_otg driver reads GSNPSID (offset 0x40) during probe; if it
 * sees 0 it logs "Bad value for SNPSID" and the failed probe's remove path
 * deadlocks in destroy_workqueue (drain_workqueue -> mutex_lock), panicking
 * the kernel.  Return a valid Synopsys ID (high 16 bits 0x4f54 = "OT") so the
 * probe recognises the controller.  Other registers return 0. */
#define TCC8031_DWC_OTG_BASE  0x11980000ULL
#define TCC8031_DWC_OTG_SIZE  0x1000
#define DWC_OTG_GSNPSID       0x40
#define DWC_OTG_SNPSID_VAL    0x4f54310aULL  /* "OT" + 3.10a (driver says 3.10b) */
#define DWC_OTG_GRSTCTL       0x10
#define DWC_OTG_GRSTCTL_AHBIDLE 0x80000000ULL

static uint64_t tcc8031_dwc_otg_read(void *opaque, hwaddr addr, unsigned size)
{
    (void)opaque;
    if (addr == DWC_OTG_GSNPSID) {
        return DWC_OTG_SNPSID_VAL;
    }
    /* GRSTCTL: report AHB Idle so dwc_otg_core_reset() does not spin forever
     * waiting for the soft-reset to complete (it otherwise HANGs and blocks
     * init from ever reaching partition scanning). */
    if (addr == DWC_OTG_GRSTCTL) {
        return DWC_OTG_GRSTCTL_AHBIDLE;
    }
    return 0;
}

static void tcc8031_dwc_otg_write(void *opaque, hwaddr addr, uint64_t val,
                                  unsigned size)
{
    (void)opaque;
    (void)addr;
    (void)val;
    (void)size;
}

static const MemoryRegionOps tcc8031_dwc_otg_ops = {
    .read = tcc8031_dwc_otg_read,
    .write = tcc8031_dwc_otg_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

/* I2C controllers (telechips,tcc803x-i2c).  Eight masters at 0x16300000..0x16370000
 * plus a shared PHY/clock block at 0x163c0000.  The goodix-ts touchscreen (ga657x@5d)
 * sits on I2C2 (0x16320000); with the controller unmapped, every register read
 * returns 0/0xffffffff and the driver spins "IC working abnormally! Reset IC" while
 * toggling vcc_i2c/vdd_ana regulators — this races with init's init.rc parse and
 * wedges it on a spinlock.  Map the controllers (reads return 0 = bus idle, no
 * pending interrupt) so the touchscreen probe bails out cleanly instead of looping. */
#define TCC8031_I2C_BASE      0x16300000ULL
#define TCC8031_I2C_STRIDE    0x10000ULL /* dtb: i2c0@16300000 .. i2c7@16370000 */
#define TCC8031_I2C_SIZE      0x100      /* per-controller block (dtb: 0x1c) */
#define TCC8031_I2C_NUM       8
#define TCC8031_I2C_PHY_BASE  0x163c0000ULL
#define TCC8031_I2C_PHY_SIZE  0x1000

static uint64_t tcc8031_i2c_read(void *opaque, hwaddr addr, unsigned size)
{
    (void)opaque;
    (void)addr;
    (void)size;
    return 0;   /* bus idle, no error/NACK status */
}

static void tcc8031_i2c_write(void *opaque, hwaddr addr, uint64_t val,
                              unsigned size)
{
    (void)opaque;
    (void)addr;
    (void)val;
    (void)size;
}

static const MemoryRegionOps tcc8031_i2c_ops = {
    .read = tcc8031_i2c_read,
    .write = tcc8031_i2c_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

/* Mali GPU (arm,mali-midgard / arm,mali-bifrost @ 0x10100000).
 *
 * The dtb declares gpu0: gpu@0x10100000 with compatible "arm,mali-midgard".
 * The TCC803x carries a Mali Bifrost-class GPU; the r16p0 kernel driver prints
 * "MALI-G51" from its platform table, but the userspace DDK identifies the
 * part as GPU_ID2 0x70000000 (arch 7 = Telechips TNOx derivative) r1p1.
 * The probe reads GPU_ID (offset 0x00); with the region unmapped it reads 0
 * and aborts with "Unknown GPU ID 0" -> "Device initialization failed (-22)".
 * That is the direct reason /dev/mali never appears, which in turn is why
 * surfaceflinger's GLExtensions::initWithEGLStrings dereferences a NULL
 * eglQueryString result and SIGSEGVs every ~5s.
 *
 * We model a minimal read-mostly register set so the probe succeeds:
 *   - GPU_ID (0x00) returns the DDK-compatible GPU_ID2 value (0x70001011).
 *   - AS_PRESENT / JS_PRESENT report at least one address space and job slot.
 *   - Feature registers return plausible non-zero values.
 *   - GPU_COMMAND soft/hard reset completes asynchronously (deferred timer)
 *     and raises the GPU IRQ so kbase_pm_wait_for_reset() unblocks.
 * Writes are otherwise accepted and ignored (job execution is not emulated).
 */
#define TCC8031_MALI_BASE      0x10100000ULL
#define TCC8031_MALI_SIZE      0x4000

/* Mali GPU_ID2 register value.
 *
 * The kernel's r16p0 kbase driver prints "MALI-G51" from a compile-time
 * platform table, but the *userspace* DDK (libGLES_mali.so) performs a strict
 * compatibility check and reports:
 *   "The DDK (built for 0x70000000 r1p1 status range [0..15]) is not
 *    compatible with this Mali GPU device"
 * So the real TCC8031 part identifies as GPU_ID2 = 0x70000000 (arch major 7,
 * product major 0 -- a Telechips TNOx derivative) with version r1p1.  We must
 * return exactly that, or eglInitialize() aborts with EGL_NOT_INITIALIZED.
 *
 * GPU_ID2 bit layout:
 *   [31:28] arch major, [27:24] arch minor, [23:20] arch rev,
 *   [19:16] product major, [15:12] version major, [11:4] version minor,
 *   [3:0]   version status.
 * 0x70000000 | (1<<12 r1) | (1<<4 p1) | (1 status) = 0x70001011.
 */
#define TCC8031_MALI_GPU_ID    0x70001011ULL

/* Register offsets (Bifrost/Midgard shared ID block). */
#define MALI_GPU_ID            0x00
#define MALI_L2_FEATURES       0x04
#define MALI_TILER_FEATURES    0x0C
#define MALI_MEM_FEATURES      0x10
#define MALI_MMU_FEATURES      0x14
#define MALI_AS_PRESENT        0x18
#define MALI_JS_PRESENT        0x1C
#define MALI_GPU_IRQ_RAWSTAT   0x020
#define MALI_GPU_IRQ_CLEAR     0x024
#define MALI_GPU_IRQ_MASK      0x028
#define MALI_GPU_IRQ_STATUS    0x02C
#define MALI_GPU_COMMAND       0x030
#define MALI_GPU_STATUS        0x034

/* Implementation-specific configuration registers (JM backend, 0xf00 block).
 * The driver reads these in kbase_debug_dump_registers() after a GPU fault and
 * in kbase_gpu_interrupt(); returning plausible non-zero values (instead of 0)
 * avoids the driver treating a missing JM/TILER/L2 config as a fault. */
#define MALI_JM_CONFIG         0xF00
#define MALI_SHADER_CONFIG     0xF04
#define MALI_TILER_CONFIG      0xF08
#define MALI_L2_MMU_CONFIG     0xF0C

/* MMU address-space 0 block (0x2400..0x24ff) and global MMU regs (0x2000..).
 * Register roles were recovered from a run with TCC8031_MALI_MMU_LOG=1:
 *   0x2400 AS0_TRANSTAB_LO  translation-table (DTE) base, low 32 bits
 *   0x2404 AS0_TRANSTAB_HI  high 32 bits (always 0 here)
 *   0x2408 AS0_MEMATTR_LO   memory attributes (0x888d8f88)
 *   0x240C AS0_MEMATTR_HI   (0x4c8d)
 *   0x2418 AS0_START        driver writes 1 to (re)activate the AS
 *   0x2428 AS0_ACK/STATUS   driver polls it after START (returns 0 = acked)
 *   0x2430 AS0_CONFIG       (0x42000001 / 0x42000006)
 *   0x2434 AS0_FAULT        page-fault status (0 here)
 * The page tables are the Midgard 32-bit, 4KB-granule, 2-level format:
 *   L1 index = va[31:22] (1024 entries, 4KB table), L2 index = va[21:12]. */
#define MALI_MMU_AS0_BASE        0x2400
#define MALI_MMU_AS0_TRANSTAB_LO 0x00
#define MALI_MMU_AS0_TRANSTAB_HI 0x04
#define MALI_MMU_AS0_MEMATTR_LO  0x08
#define MALI_MMU_AS0_MEMATTR_HI  0x0C
#define MALI_MMU_AS0_START       0x18
#define MALI_MMU_AS0_CFG         0x30
#define MALI_MMU_AS0_FAULT       0x34

/* Job-slot / job-control registers (JM backend).
 * Layout verified by disassembling the kernel driver's kbase_job_hw_submit
 * and kbase_job_done (main_kernel_decompressed):
 *   slot js base = 0x1800 + js * 0x80
 *   JS_HEAD_LO=0x00, JS_HEAD_HI=0x04, JS_TAIL_LO=0x08, JS_TAIL_HI=0x0c,
 *   JS_AFFINITY_LO=0x10, JS_AFFINITY_HI=0x14, JS_CONFIG=0x18,
 *   JS_COMMAND=0x20, JS_STATUS=0x24,
 *   JS_HEAD_NEXT_LO=0x40, JS_HEAD_NEXT_HI=0x44,
 *   JS_AFFINITY_NEXT_LO=0x50, JS_AFFINITY_NEXT_HI=0x54,
 *   JS_CONFIG_NEXT=0x58, JS_COMMAND_NEXT=0x60, JS_FLUSH_ID_NEXT=0x70.
 * The driver submits on **slot 1** (writes HEAD_NEXT_LO at 0x18c0,
 * COMMAND_NEXT at 0x18e0 and reads JS1_STATUS at 0x18a4); decoding those as
 * slot 0 (an older, wrong +0x80-shifted map) made the JOB done bit land on
 * the wrong slot (spurious on slot 0) and mis-decoded the driver's
 * JS1_COMMAND soft/hard-stop writes at 0x18a0. */
#define MALI_JOB_IRQ_RAWSTAT   0x1000
#define MALI_JOB_IRQ_CLEAR     0x1004
#define MALI_JOB_IRQ_MASK      0x1008
#define MALI_JOB_IRQ_STATUS    0x100C
#define MALI_JOB_IRQ_JS_STATE  0x1010
#define MALI_JS0_BASE          0x1800
#define MALI_JS1_BASE          0x1880
#define MALI_JS2_BASE          0x1900
#define MALI_JS_STRIDE         0x80
#define MALI_JS_HEAD_LO        0x00
#define MALI_JS_HEAD_HI        0x04
#define MALI_JS_TAIL_LO        0x08
#define MALI_JS_TAIL_HI        0x0C
#define MALI_JS_AFFINITY_LO    0x10
#define MALI_JS_AFFINITY_HI    0x14
#define MALI_JS_CONFIG         0x18
#define MALI_JS_COMMAND        0x20   /* current command (WO) */
#define MALI_JS_STATUS         0x24   /* current job status (RO) */
#define MALI_JS_HEAD_NEXT_LO   0x40
#define MALI_JS_HEAD_NEXT_HI   0x44
#define MALI_JS_AFFINITY_NEXT_LO 0x50
#define MALI_JS_AFFINITY_NEXT_HI 0x54
#define MALI_JS_CONFIG_NEXT    0x58
#define MALI_JS_COMMAND_NEXT   0x60   /* write START=1 to launch the job */
#define MALI_JS_FLUSH_ID_NEXT  0x70

/* Job-slot done bits (JOB_IRQ_RAWSTAT), JS0/1/2 = bit 0/1/2. */
#define MALI_JS_DONE(js)       (1U << (js))
#define MALI_JS_COMMAND_START  0x1

/* JS_STATUS register values (from mali_midg_regmap_jm.h, kept in sync with
 * enum base_jd_event_code in mali_base_kernel.h):
 *   0x00 = NO_EXCEPTION (job completed normally / DONE)
 *   0x02 = INTERRUPTED
 *   0x03 = STOPPED (soft-stopped)
 *   0x04 = TERMINATED (hard-stopped)
 *   0x08 = ACTIVE (job is running on the slot; confirmed by panfrost:
 *          "status 0x8 = ACTIVE")
 * 0x40.. = FAULT codes.
 * The r16p0 driver maps JS_STATUS -> base_jd_event_code via
 * kbasep_get_js_status(); a normally-completed job returns 0x00 (DONE). */
#define MALI_JS_STATUS_DONE       0x0
#define MALI_JS_STATUS_STOPPED    0x3
#define MALI_JS_STATUS_TERMINATED 0x4
#define MALI_JS_STATUS_ACTIVE     0x8

/* JS_COMMAND stop variants (decoded from the driver's soft-stop/hard-stop
 * helper): soft-stop = 2 (generic) or 4/6 (slot variants), hard-stop = 3
 * (generic) or 5/7; bit0 selects hard-stop. */
#define MALI_JS_CMD_SOFT_STOP   0x2
#define MALI_JS_CMD_HARD_STOP   0x3

/* IRQ flag bits (GPU_IRQ_RAWSTAT / STATUS / CLEAR). */
#define MALI_IRQ_RESET_COMPLETED  (1U << 8)
#define MALI_IRQ_POWER_CHANGED_ALL (1U << 10)

/* GPU_COMMAND codes. */
#define MALI_CMD_SOFT_RESET     0x01
#define MALI_CMD_HARD_RESET     0x02

/* GPU_STATUS bits. */
#define MALI_STATUS_RESET_COMPLETED (1U << 8)

/* Per-instance state: reset-completion and IRQ flags we expose to the guest.
 * We keep a single static struct because there is only ever one Mali GPU. */
typedef struct TCC8031MaliState {
    uint32_t irq_rawstat;
    uint32_t irq_mask;
    qemu_irq irq_gpu;   /* "GPU" IRQ line (SPI 130), asserted on reset done */
    qemu_irq irq_job;   /* "JOB" IRQ line (SPI 128), asserted on job done */
    QEMUTimer *reset_timer; /* delays RESET_COMPLETED until after the driver
                               unmasked it (matches real async reset) */
    QEMUTimer *job_timer;   /* delays JOB done until after job submission */
    uint32_t job_rawstat;   /* JOB_IRQ_RAWSTAT (done bits per slot) */
    uint32_t job_mask;      /* JOB_IRQ_MASK */
    uint32_t pending_mask;  /* bit js: job submitted, done timer pending */
    uint32_t js_queued[3];  /* queued NEXT jobs per slot (Midgard hw queue:
                               HEAD runs, NEXT waits; second START on a busy
                               slot queues there instead of being merged) */
    uint32_t js_status[3];  /* per-slot JS_STATUS (0=DONE/idle, 8=ACTIVE) */
    uint32_t job_js_state;  /* JOB_IRQ_JS_STATE: active snapshot since last
                               JOB_IRQ_CLEAR (bit js = HEAD active, bit js+16
                               = NEXT busy) */
    uint32_t js_head_next_lo[3]; /* JS_HEAD_NEXT_LO per slot (job chain head) */
    uint32_t js_head_next_hi[3]; /* JS_HEAD_NEXT_HI per slot */
    uint32_t js_command_next[3]; /* last JS_COMMAND_NEXT write per slot */
    /* MMU address space 0 (0x2400 block) -- enough to walk the page tables
     * and translate a job chain's GPU virtual address to guest RAM. */
    uint32_t mmu_as0_regs[0x100 / 4];   /* raw AS0 window */
    uint64_t mmu_dte_addr;             /* TRANSTAB base (AS0) */
    uint32_t mmu_memattr_lo, mmu_memattr_hi;
    uint32_t mmu_cfg;
    uint32_t jobs_submitted;
    uint32_t jobs_walk_ok;
    uint32_t jobs_walk_fail;
    int pt_dumped;
    /* Decoded job-chain statistics: header tag at chain+0x10 and the map
     * status of the GPU-VA pointers embedded in the chain. */
    uint32_t chain_ptr_ok, chain_ptr_fail;
    struct { uint32_t tag; uint32_t count; } chain_kinds[8];
    int n_chain_kinds;
} TCC8031MaliState;

static TCC8031MaliState tcc8031_mali_state;

/* Raise/deassert the GPU IRQ line.
 *
 * Real Midgard semantics: the line is asserted only while a masked raw
 * interrupt is pending, i.e. IRQ = (RAWSTAT & MASK) != 0.  The raw status bit
 * stays latched when masked and fires as soon as the driver unmasks it.
 * Ignoring MASK here caused a level-triggered storm: if the deferred
 * reset-done landed while GPU_IRQ_MASK was temporarily 0 (the driver masks
 * during its reset sequence), the line was asserted although the handler
 * read STATUS = RAWSTAT & MASK = 0 -> IRQ_NONE -> "irq 57: nobody cared" ->
 * "Disabling IRQ #57" -> kbase dead -> boot stalls. */
static void tcc8031_mali_update_irq(TCC8031MaliState *s)
{
    int level = (s->irq_rawstat & s->irq_mask) ? 1 : 0;
    if (s->irq_gpu) {
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] update_irq level=%d rawstat=0x%x mask=0x%x\n",
                    level, s->irq_rawstat, s->irq_mask);
        }
        qemu_set_irq(s->irq_gpu, level);
    }
}

/* Deferred reset completion: the driver writes GPU_COMMAND=SOFT/HARD_RESET and
 * *then* unmasks RESET_COMPLETED in GPU_IRQ_MASK before entering wait_event().
 * A real GPU finishes the reset asynchronously, so the interrupt fires only
 * after the mask is set.  We replicate that with a short virtual-time delay;
 * firing RESET_COMPLETED synchronously inside the GPU_COMMAND write makes the
 * handler observe STATUS=RAWSTAT&MASK==0 and never call kbase_pm_reset_done. */
static void tcc8031_mali_reset_done_cb(void *opaque)
{
    TCC8031MaliState *s = opaque;
    s->irq_rawstat |= MALI_IRQ_RESET_COMPLETED;
    if (getenv("TCC8031_MALI_LOG")) {
        fprintf(stderr, "[mali] reset_done (deferred) rawstat=0x%x mask=0x%x\n",
                s->irq_rawstat, s->irq_mask);
    }
    tcc8031_mali_update_irq(s);
}

/* Deferred job completion: when the driver submits a job (writes
 * JS_COMMAND_NEXT = JS_COMMAND_START), a real GPU executes it and raises the
 * JOB_IRQ done bit when finished.  We don't execute jobs; instead we mark the
 * slot done shortly after submission and raise the JOB IRQ, so the driver's
 * job-done handler runs and the framework can progress instead of hitting the
 * "Job Hard-Stopped" watchdog every 5s.
 *
 * Correct JS_STATUS state machine (mali_midg_regmap_jm.h):
 *   submit (COMMAND_NEXT=START) -> JS_STATUS = ACTIVE (0x8)
 *   job finished                 -> JS_STATUS = 0x0 (DONE), raise JOB_IRQ done
 * JOB_IRQ_JS_STATE bit js reflects whether the slot was ACTIVE when the done
 * interrupt was latched; for a normally-completed job it is 0 (HEAD no longer
 * active), which keeps the driver's nr_done = nr_atoms_submitted >= 1 and
 * avoids "Spurious interrupt on slot 0". */
static void tcc8031_mali_job_done_cb(void *opaque)
{
    TCC8031MaliState *s = opaque;
    uint32_t m = s->pending_mask;
    uint32_t more = 0;
    uint64_t delay_ns = 20 * 1000000ULL;
    const char *d = getenv("TCC8031_MALI_JOB_DELAY_MS");

    if (d) {
        delay_ns = (uint64_t)strtoull(d, NULL, 10) * 1000000ULL;
    }
    if (!m) {
        return;
    }
    for (int js = 0; js < 3; js++) {
        if (!(m & (1U << js))) {
            continue;
        }
        /* Current job on this slot finished: latch its done bit. */
        s->job_rawstat |= MALI_JS_DONE(js);
        if (s->js_queued[js] > 0) {
            /* Midgard hardware queue depth 2: the NEXT job (submitted with a
             * second COMMAND_NEXT=START while the slot was busy) becomes the
             * new HEAD immediately.  Per kbase's nr_done accounting
             *   nr_done = nr_atoms_submitted - (JS_STATE bit js)
             *                              - (JS_STATE bit js+16)
             * the done interrupt for the finished job must be raised while
             * the new job shows as HEAD active (bit js=1, bit js+16=0).
             * It completes on a later timer tick of its own. */
            s->js_queued[js]--;
            s->js_status[js] = MALI_JS_STATUS_ACTIVE;
            s->job_js_state = (s->job_js_state & ~(1U << (js + 16))) |
                              (1U << js);
            more |= (1U << js);
        } else {
            s->pending_mask &= ~(1U << js);
            s->js_status[js] = MALI_JS_STATUS_DONE;   /* slot finished (0x0) */
            /* No job active -> JS_STATE bit js = 0 keeps the driver's
             * nr_done = nr_atoms_submitted >= 1 (no spurious interrupt). */
            s->job_js_state &= ~((1U << js) | (1U << (js + 16)));
        }
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] job done js=%d job_rawstat=0x%x mask=0x%x "
                    "js_status=0x%x job_js_state=0x%x queued_left=%u\n",
                    js, s->job_rawstat, s->job_mask,
                    s->js_status[js], s->job_js_state, s->js_queued[js]);
        }
    }
    if (s->irq_job) {
        int level = (s->job_rawstat & s->job_mask) ? 1 : 0;
        qemu_set_irq(s->irq_job, level);
    }
    if (more) {
        /* Finish the queued NEXT job(s) one delay later. */
        timer_mod(s->job_timer,
                  qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + delay_ns);
    }
}

/* ---- GPU address space (MMU) + job-chain parsing -----------------------
 *
 * With TCC8031_MALI_MMU_LOG=1 the AS0 register window (0x2400) is tracked:
 * the driver programs TRANSTAB_LO/HI (DTE base = root page-table pointer),
 * MEMATTR and then issues an AS command.  With the root pointer known the
 * model can walk the GPU page tables and translate the job-chain head that
 * the driver writes to JS_HEAD_NEXT_LO, so a submission can be checked
 * against real GPU memory instead of being treated as an opaque "done".
 *
 * Page-table layout (recovered from TCC8031_MALI_PTDUMP dumps and BFS over
 * the table graph):
 *   - every table is one 4KB page: 512 x 64-bit descriptors (9-bit index)
 *   - 4 levels, indices taken from va bits [39:30] / [29:21] / [20:12]
 *     (level 0..2) with the leaf descriptor in the 4th table:
 *         va>>39, va>>30, va>>21, va>>12  (each & 0x1ff)
 *   - pointer descriptor : flags 0x403, next table PA in bits [31:12]
 *   - leaf descriptor    : bit 62 set, PA in bits [31:12],
 *                          flags 0x443 (read-only?) / 0x4c3 (read-write)
 *   - unmapped slot      : 0x2
 *
 * Set TCC8031_MALI_PARSE=1 to dump the decoded chain headers. */

static bool mali_guest_read(TCC8031MaliState *s, uint64_t pa, void *buf,
                            size_t len)
{
    (void)s;
    if (pa < TCC8031_RAM_BASE || pa + len > TCC8031_RAM_BASE + tcc8031_ram_size) {
        return false;
    }
    return address_space_read(&address_space_memory, pa, MEMTXATTRS_UNSPECIFIED,
                              buf, len) == MEMTX_OK;
}

static bool mali_gpu_va_to_pa(TCC8031MaliState *s, uint64_t va, uint64_t *pa,
                              uint64_t *leaf_desc)
{
    static const int shifts[4] = { 39, 30, 21, 12 };
    uint64_t tab, e = 0, dummy;
    uint32_t idx;

    *leaf_desc = 0;
    tab = s->mmu_dte_addr & ~0xfffULL;
    if (!tab) {
        return false;
    }
    for (int level = 0; level < 4; level++) {
        idx = (uint32_t)((va >> shifts[level]) & 0x1ff);
        if (!mali_guest_read(s, tab + (uint64_t)idx * 8, &e, 8)) {
            if (getenv("TCC8031_MALI_WALK")) {
                fprintf(stderr, "[mali]   walk L%d idx=%u tab=0x%" PRIx64
                        " UNREADABLE\n", level, idx, tab);
            }
            return false;
        }
        if (getenv("TCC8031_MALI_WALK")) {
            fprintf(stderr, "[mali]   walk L%d idx=%u tab=0x%" PRIx64
                    " e=0x%" PRIx64 "\n", level, idx, tab, e);
        }
        if (level == 3) {
            /* Leaf: bit 54 set (0x0040_0000_0000_0000), PA in [31:12],
             * permission bits 0x443/0x4c3 in [11:0] (observed 0x0040000087030443). */
            if (!(e & (1ULL << 54)) || !(e & 0xfffff000ULL)) {
                return false;
            }
            break;
        }
        /* pointer: flags 0x403 (bit0, bit1, bit10) */
        if ((e & 0x403ULL) != 0x403ULL) {
            return false;
        }
        tab = e & 0xfffff000ULL;
        if (!tab) {
            return false;
        }
    }
    *leaf_desc = e;
    *pa = (e & 0xfffff000ULL) | (va & 0xfff);
    return mali_guest_read(s, *pa, &dummy, 1);
}

/* Translate and dump the job chain at `head` (GPU VA).  The chain contents
 * are logged as raw 32-bit words so the header layout can be confirmed from
 * a real trace; TCC8031_MALI_PARSE also follows the chain's next pointer. */
static void mali_parse_job_chain(TCC8031MaliState *s, int js, uint64_t head)
{
    uint64_t pa = 0, leaf = 0;
    uint32_t w[32];
    bool verbose = getenv("TCC8031_MALI_PARSE") != NULL;

    s->jobs_submitted++;
    {
        const char *ptd = getenv("TCC8031_MALI_PTDUMP");
        if (ptd && !s->pt_dumped) {
            uint64_t base = s->mmu_dte_addr & ~0xfffULL;
            size_t len = 1024 * 1024;
            uint8_t *buf = g_malloc(len);
            s->pt_dumped = 1;
            if (base && mali_guest_read(s, base, buf, len)) {
                FILE *fp = fopen(ptd, "wb");
                if (fp) {
                    fwrite(buf, 1, len, fp);
                    fclose(fp);
                    fprintf(stderr, "[mali] PTDUMP base=0x%" PRIx64
                            " len=%zu head=0x%" PRIx64 "\n", base, len, head);
                }
            }
            g_free(buf);
        }
    }
    if (!mali_gpu_va_to_pa(s, head, &pa, &leaf)) {
        s->jobs_walk_fail++;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JS%d job head=0x%" PRIx64
                    " -> TRANSLATE FAIL (dte=0x%" PRIx64
                    ") [ok=%u fail=%u]\n",
                    js, head, s->mmu_dte_addr, s->jobs_walk_ok,
                    s->jobs_walk_fail);
        }
        return;
    }
    s->jobs_walk_ok++;
    memset(w, 0, sizeof(w));
    if (!mali_guest_read(s, pa, w, sizeof(w))) {
        return;
    }
    if (getenv("TCC8031_MALI_LOG")) {
        fprintf(stderr, "[mali] JS%d job head=0x%" PRIx64 " -> pa=0x%" PRIx64
                " leaf=0x%" PRIx64 " ok=%u fail=%u\n",
                js, head, pa, leaf, s->jobs_walk_ok, s->jobs_walk_fail);
    }
    if (verbose) {
        fprintf(stderr, "[mali] JS%d chain@0x%" PRIx64 ":", js, pa);
        for (int i = 0; i < 32; i++) {
            fprintf(stderr, "%s%08x", (i % 4) ? " " : " | ", w[i]);
        }
        fprintf(stderr, "\n");
    }
    /* Decode the chain header (Midgard job-chain sample observed shape):
     *   +0x10 job-header tag : 0x00010013 / 0x0001000f / 0x0001000b
     *   +0x18..+0x7c        : GPU-VA pointers (shader/tiler descriptors)
     * Classify the job by tag and verify that every GPU VA embedded in the
     * chain also resolves through the page tables -- this is the "the MMU
     * really sees this job" feedback that does not rely on blind completion. */
    {
        uint32_t tag = w[4];
        int ptr_ok = 0, ptr_fail = 0, kind = -1;

        for (int i = 0; i < s->n_chain_kinds; i++) {
            if (s->chain_kinds[i].tag == tag) {
                kind = i;
                break;
            }
        }
        if (kind < 0 && s->n_chain_kinds < 8) {
            kind = s->n_chain_kinds++;
            s->chain_kinds[kind].tag = tag;
            s->chain_kinds[kind].count = 0;
        }
        if (kind >= 0) {
            s->chain_kinds[kind].count++;
        }
        for (int i = 0; i < 32; i++) {
            uint64_t cand = w[i];
            uint64_t ppa, pleaf;
            if (cand < 0x80000000ULL || cand >= 0xc0000000ULL) {
                continue;
            }
            if (mali_gpu_va_to_pa(s, cand, &ppa, &pleaf) ||
                mali_gpu_va_to_pa(s, cand & ~3ULL, &ppa, &pleaf)) {
                ptr_ok++;
            } else {
                ptr_fail++;
            }
        }
        s->chain_ptr_ok += ptr_ok;
        s->chain_ptr_fail += ptr_fail;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JS%d chain tag=0x%x kind=%d ptrs_ok=%d "
                    "ptrs_fail=%d (total kinds:", js, tag, kind, ptr_ok,
                    ptr_fail);
            for (int i = 0; i < s->n_chain_kinds; i++) {
                fprintf(stderr, " 0x%x=%u", s->chain_kinds[i].tag,
                        s->chain_kinds[i].count);
            }
            fprintf(stderr, " ptrs_total=%u/%u)\n", s->chain_ptr_ok,
                    s->chain_ptr_ok + s->chain_ptr_fail);
        }
    }
}

static uint64_t tcc8031_mali_read(void *opaque, hwaddr addr, unsigned size)
{
    TCC8031MaliState *s = opaque;
    (void)size;
    /* MMU AS0 window: return what the driver wrote (0 before any write, which
     * keeps the 0x2428 poll returning 0 = command acked, as before). */
    if (addr >= MALI_MMU_AS0_BASE && addr < MALI_MMU_AS0_BASE + 0x100) {
        uint32_t off = addr - MALI_MMU_AS0_BASE;
        if (getenv("TCC8031_MALI_MMU_LOG") && off != 0x28) {
            fprintf(stderr, "[mali] R MMU reg=0x%lx -> 0x%x\n",
                    (unsigned long)addr, s->mmu_as0_regs[off >> 2]);
        }
        return s->mmu_as0_regs[off >> 2];
    }
    switch (addr) {
    case MALI_GPU_ID:
        return TCC8031_MALI_GPU_ID;
    case MALI_AS_PRESENT:
        return 0x1;              /* one MMU address space (AS0) */
    case MALI_JS_PRESENT:
        return 0x3;              /* two job slots (JS0, JS1) */
    case MALI_L2_FEATURES:
        return 0x00000001;       /* L2 present, 64KB */
    case MALI_MMU_FEATURES:
        return 0x2830;           /* 4KB granule, PA range 4GB, coherent walk */
    case MALI_TILER_FEATURES:
        return 0x09;             /* 16KB tiler bin, 2048x2048 max */
    case MALI_MEM_FEATURES:
        return 0x3;              /* L2 64KB, GROUPS 1 */
    case MALI_GPU_IRQ_RAWSTAT:
        return s->irq_rawstat;
    case MALI_GPU_IRQ_STATUS:
        /* STATUS = RAWSTAT & MASK (masked view). */
        return s->irq_rawstat & s->irq_mask;
    case MALI_GPU_IRQ_MASK:
        return s->irq_mask;
    case MALI_GPU_STATUS:
        /* Reflect reset-completed in the STATUS register too. */
        return (s->irq_rawstat & MALI_IRQ_RESET_COMPLETED) ?
               MALI_STATUS_RESET_COMPLETED : 0;
    /* Implementation-specific config registers: return plausible non-zero
     * defaults so the driver doesn't read 0 and treat it as a fault. */
    case MALI_JM_CONFIG:
        return 0x1;      /* JM present, default job manager config */
    case MALI_SHADER_CONFIG:
        return 0x1;      /* one shader core */
    case MALI_TILER_CONFIG:
        return 0x1;      /* tiler present */
    case MALI_L2_MMU_CONFIG:
        return 0x1;      /* L2/MMU coherent */
    /* Job control registers. */
    case MALI_JOB_IRQ_RAWSTAT:
        return s->job_rawstat;
    case MALI_JOB_IRQ_STATUS:
        return s->job_rawstat & s->job_mask;
    case MALI_JOB_IRQ_MASK:
        return s->job_mask;
    case MALI_JOB_IRQ_JS_STATE:
        /* Active snapshot since last JOB_IRQ_CLEAR.  A normally-completed
         * job has bit js cleared (not active) so the driver computes
         * nr_done = nr_atoms_submitted >= 1 and does not report a spurious
         * interrupt. */
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] R JOB_IRQ_JS_STATE -> 0x%x "
                    "(job_rawstat=0x%x js0_status=0x%x)\n",
                    s->job_js_state, s->job_rawstat, s->js_status[0]);
        }
        return s->job_js_state;
    case MALI_JS0_BASE + MALI_JS_STATUS:
        return s->js_status[0];
    case MALI_JS1_BASE + MALI_JS_STATUS:
        return s->js_status[1];
    case MALI_JS2_BASE + MALI_JS_STATUS:
        return s->js_status[2];
    /* Job queue head/tail pointers.  The driver reads JS_HEAD_LO after a
     * fault/done to locate the job chain; returning the submitted HEAD_NEXT
     * value (rather than 0) lets it correlate the job with the atom it
     * submitted and avoids treating a completed job as a fault. */
    case MALI_JS0_BASE + MALI_JS_HEAD_LO:
        return s->js_head_next_lo[0];
    case MALI_JS1_BASE + MALI_JS_HEAD_LO:
        return s->js_head_next_lo[1];
    case MALI_JS2_BASE + MALI_JS_HEAD_LO:
        return s->js_head_next_lo[2];
    case MALI_JS0_BASE + MALI_JS_HEAD_HI:
        return s->js_head_next_hi[0];
    case MALI_JS1_BASE + MALI_JS_HEAD_HI:
        return s->js_head_next_hi[1];
    case MALI_JS2_BASE + MALI_JS_HEAD_HI:
        return s->js_head_next_hi[2];
    case MALI_JS0_BASE + MALI_JS_HEAD_NEXT_LO:
        return s->js_head_next_lo[0];
    case MALI_JS1_BASE + MALI_JS_HEAD_NEXT_LO:
        return s->js_head_next_lo[1];
    case MALI_JS2_BASE + MALI_JS_HEAD_NEXT_LO:
        return s->js_head_next_lo[2];
    case MALI_JS0_BASE + MALI_JS_HEAD_NEXT_HI:
        return s->js_head_next_hi[0];
    case MALI_JS1_BASE + MALI_JS_HEAD_NEXT_HI:
        return s->js_head_next_hi[1];
    case MALI_JS2_BASE + MALI_JS_HEAD_NEXT_HI:
        return s->js_head_next_hi[2];
    case MALI_JS0_BASE + MALI_JS_COMMAND_NEXT:
        return s->js_command_next[0];
    case MALI_JS1_BASE + MALI_JS_COMMAND_NEXT:
        return s->js_command_next[1];
    case MALI_JS2_BASE + MALI_JS_COMMAND_NEXT:
        return s->js_command_next[2];
    default:
        if (getenv("TCC8031_MALI_MMU_LOG") && addr >= 0x2000 && addr < 0x3000) {
            static int mmu_rlog;
            if (mmu_rlog++ < 20000) {
                fprintf(stderr, "[mali] R MMU reg=0x%lx\n",
                        (unsigned long)addr);
            }
        }
        if (getenv("TCC8031_MALI_LOG") && addr >= 0x800 && addr < 0x2000) {
            fprintf(stderr, "[mali] R reg=0x%lx (unhandled)\n",
                    (unsigned long)addr);
        }
        return 0;
    }
}

static void tcc8031_mali_write(void *opaque, hwaddr addr, uint64_t val,
                               unsigned size)
{
    TCC8031MaliState *s = opaque;
    (void)size;
    /* MMU AS0 window (0x2400): capture the page-table root and attributes. */
    if (addr >= MALI_MMU_AS0_BASE && addr < MALI_MMU_AS0_BASE + 0x100) {
        uint32_t off = addr - MALI_MMU_AS0_BASE;
        uint32_t v32 = (uint32_t)val;
        s->mmu_as0_regs[off >> 2] = v32;
        if (getenv("TCC8031_MALI_MMU_LOG") && off != 0x28) {
            fprintf(stderr, "[mali] W MMU reg=0x%lx val=0x%x\n",
                    (unsigned long)addr, v32);
        }
        switch (off) {
        case MALI_MMU_AS0_TRANSTAB_LO:
            s->mmu_dte_addr =
                (s->mmu_dte_addr & 0xffffffff00000000ULL) | v32;
            break;
        case MALI_MMU_AS0_TRANSTAB_HI:
            s->mmu_dte_addr =
                (s->mmu_dte_addr & 0xffffffffULL) | ((uint64_t)v32 << 32);
            break;
        case MALI_MMU_AS0_MEMATTR_LO:
            s->mmu_memattr_lo = v32;
            break;
        case MALI_MMU_AS0_MEMATTR_HI:
            s->mmu_memattr_hi = v32;
            break;
        case MALI_MMU_AS0_CFG:
            s->mmu_cfg = v32;
            break;
        case MALI_MMU_AS0_START:
            /* AS re-activation: the hardware would lock the MMU, load the new
             * DTE + attributes and ack via 0x2428 (driver polls it).  Our
             * reads of 0x2428 return 0, i.e. immediately acked. */
            if (getenv("TCC8031_MALI_LOG")) {
                fprintf(stderr, "[mali] MMU AS0 START=0x%x dte=0x%" PRIx64
                        " memattr=0x%x/0x%x cfg=0x%x\n",
                        v32, s->mmu_dte_addr, s->mmu_memattr_lo,
                        s->mmu_memattr_hi, s->mmu_cfg);
            }
            break;
        default:
            break;
        }
        return;
    }
    switch (addr) {
    case MALI_GPU_COMMAND:
        /* A soft or hard reset "completes" asynchronously.  Schedule the
         * RESET_COMPLETED interrupt a short virtual-time later so it fires
         * after the driver has unmasked it in GPU_IRQ_MASK (which happens
         * right after this write).  Firing synchronously makes the handler
         * read STATUS=RAWSTAT&MASK==0 and miss the reset entirely. */
        if (val == MALI_CMD_SOFT_RESET || val == MALI_CMD_HARD_RESET) {
            if (getenv("TCC8031_MALI_LOG")) {
                fprintf(stderr, "[mali] GPU_COMMAND=0x%x -> schedule reset\n",
                        (unsigned)val);
            }
            timer_mod(s->reset_timer,
                      qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + 1 * 1000000ULL);
        }
        break;
    case MALI_GPU_IRQ_CLEAR:
        /* Writing 1 clears the corresponding raw flag; drop the IRQ line when
         * the driver acknowledges RESET_COMPLETED. */
        s->irq_rawstat &= ~((uint32_t)val);
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] IRQ_CLEAR=0x%x -> rawstat=0x%x\n",
                    (unsigned)val, s->irq_rawstat);
        }
        tcc8031_mali_update_irq(s);
        break;
    case MALI_GPU_IRQ_MASK:
        s->irq_mask = (uint32_t)val;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] IRQ_MASK=0x%x\n", (unsigned)val);
        }
        /* Unmasking a latched raw bit must raise the line; masking it must
         * drop the line even if the raw bit is still pending. */
        tcc8031_mali_update_irq(s);
        break;
    /* Job control registers. */
    case MALI_JOB_IRQ_CLEAR:
        s->job_rawstat &= ~((uint32_t)val);
        /* When the driver clears a slot's done bit, reset its JS_STATUS too
         * (back to idle), and reset the JOB_IRQ_JS_STATE snapshot bit for that
         * slot (the register is "status==active snapshot from the last
         * JOB_IRQ_CLEAR", so a clear resets it). */
        for (int j = 0; j < 3; j++) {
            if (val & MALI_JS_DONE(j)) {
                /* Clearing the done raw bit acknowledges the finished job;
                 * it must not disturb a still-running/queued job on the same
                 * slot (the hardware queue keeps HEAD/NEXT active bits). */
                if (s->pending_mask & (1U << j)) {
                    s->js_status[j] = MALI_JS_STATUS_ACTIVE;
                    s->job_js_state |= (1U << j);
                } else {
                    s->js_status[j] = MALI_JS_STATUS_DONE;
                    s->job_js_state &= ~((1U << j) | (1U << (j + 16)));
                }
            }
        }
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JOB_IRQ_CLEAR=0x%x -> job_rawstat=0x%x "
                    "job_js_state=0x%x\n",
                    (unsigned)val, s->job_rawstat, s->job_js_state);
        }
        if (s->irq_job) {
            qemu_set_irq(s->irq_job, (s->job_rawstat & s->job_mask) ? 1 : 0);
        }
        break;
    case MALI_JOB_IRQ_MASK:
        s->job_mask = (uint32_t)val;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JOB_IRQ_MASK=0x%x\n", (unsigned)val);
        }
        /* Same RAWSTAT & MASK rule as the GPU line: a done bit latched while
         * masked fires when unmasked, and masking drops a pending line. */
        if (s->irq_job) {
            qemu_set_irq(s->irq_job,
                         (s->job_rawstat & s->job_mask) ? 1 : 0);
        }
        break;
    /* JS_HEAD_NEXT_LO/HI: the driver writes the job chain head pointer before
     * JS_COMMAND_NEXT=START.  Record it so JS_HEAD_LO (read back after done /
     * fault) returns the submitted value instead of 0. */
    case MALI_JS0_BASE + MALI_JS_HEAD_NEXT_LO:
        s->js_head_next_lo[0] = (uint32_t)val;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JS0 HEAD_NEXT_LO=0x%x\n", (unsigned)val);
        }
        break;
    case MALI_JS1_BASE + MALI_JS_HEAD_NEXT_LO:
        s->js_head_next_lo[1] = (uint32_t)val;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JS1 HEAD_NEXT_LO=0x%x\n", (unsigned)val);
        }
        break;
    case MALI_JS2_BASE + MALI_JS_HEAD_NEXT_LO:
        s->js_head_next_lo[2] = (uint32_t)val;
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] JS2 HEAD_NEXT_LO=0x%x\n", (unsigned)val);
        }
        break;
    case MALI_JS0_BASE + MALI_JS_HEAD_NEXT_HI:
        s->js_head_next_hi[0] = (uint32_t)val;
        break;
    case MALI_JS1_BASE + MALI_JS_HEAD_NEXT_HI:
        s->js_head_next_hi[1] = (uint32_t)val;
        break;
    case MALI_JS2_BASE + MALI_JS_HEAD_NEXT_HI:
        s->js_head_next_hi[2] = (uint32_t)val;
        break;
    /* Job-slot NEXT registers written by kbase_job_hw_submit before the
     * launch: only the head pointer needs to be remembered (it is read back
     * through JS_HEAD_LO after done/fault); the rest are accepted silently. */
    case MALI_JS0_BASE + MALI_JS_AFFINITY_NEXT_LO:
    case MALI_JS1_BASE + MALI_JS_AFFINITY_NEXT_LO:
    case MALI_JS2_BASE + MALI_JS_AFFINITY_NEXT_LO:
    case MALI_JS0_BASE + MALI_JS_AFFINITY_NEXT_HI:
    case MALI_JS1_BASE + MALI_JS_AFFINITY_NEXT_HI:
    case MALI_JS2_BASE + MALI_JS_AFFINITY_NEXT_HI:
    case MALI_JS0_BASE + MALI_JS_CONFIG_NEXT:
    case MALI_JS1_BASE + MALI_JS_CONFIG_NEXT:
    case MALI_JS2_BASE + MALI_JS_CONFIG_NEXT:
    case MALI_JS0_BASE + MALI_JS_FLUSH_ID_NEXT:
    case MALI_JS1_BASE + MALI_JS_FLUSH_ID_NEXT:
    case MALI_JS2_BASE + MALI_JS_FLUSH_ID_NEXT:
    case MALI_JS0_BASE + MALI_JS_TAIL_LO:
    case MALI_JS1_BASE + MALI_JS_TAIL_LO:
    case MALI_JS2_BASE + MALI_JS_TAIL_LO:
    case MALI_JS0_BASE + MALI_JS_TAIL_HI:
    case MALI_JS1_BASE + MALI_JS_TAIL_HI:
    case MALI_JS2_BASE + MALI_JS_TAIL_HI:
    case MALI_JS0_BASE + MALI_JS_AFFINITY_LO:
    case MALI_JS1_BASE + MALI_JS_AFFINITY_LO:
    case MALI_JS2_BASE + MALI_JS_AFFINITY_LO:
    case MALI_JS0_BASE + MALI_JS_AFFINITY_HI:
    case MALI_JS1_BASE + MALI_JS_AFFINITY_HI:
    case MALI_JS2_BASE + MALI_JS_AFFINITY_HI:
    case MALI_JS0_BASE + MALI_JS_CONFIG:
    case MALI_JS1_BASE + MALI_JS_CONFIG:
    case MALI_JS2_BASE + MALI_JS_CONFIG:
        break;
    case MALI_JS0_BASE + MALI_JS_COMMAND_NEXT:
    case MALI_JS1_BASE + MALI_JS_COMMAND_NEXT:
    case MALI_JS2_BASE + MALI_JS_COMMAND_NEXT:
        /* Job submission: JS_COMMAND_NEXT = START.  The driver uses slot 1
         * (0x1880 block) but decode the slot generically from the address. */
        s->js_command_next[(addr - MALI_JS0_BASE) / MALI_JS_STRIDE] = (uint32_t)val;
        if (val & MALI_JS_COMMAND_START) {
            int js = (addr - MALI_JS0_BASE) / MALI_JS_STRIDE;
            int slot_busy = (s->pending_mask & (1U << js)) != 0;
            int was_pending = (s->pending_mask != 0);
            s->pending_mask |= (1U << js);
            /* The hardware consumes the NEXT command when it takes the job:
             * JS_COMMAND_NEXT reads back 0 afterwards. */
            s->js_command_next[js] = 0;
            s->js_status[js] = MALI_JS_STATUS_ACTIVE;  /* job now running */
            if (slot_busy) {
                /* Slot already has a running (HEAD) job: this START goes to
                 * the hardware NEXT queue (depth 2).  It will only complete
                 * after the current job finishes.  JS_STATE shows NEXT busy
                 * (bit js+16) while both are in flight. */
                s->js_queued[js]++;
                s->job_js_state |= (1U << (js + 16));
                if (getenv("TCC8031_MALI_LOG")) {
                    fprintf(stderr, "[mali] JS%d COMMAND_NEXT=START -> queued "
                            "as NEXT (queued=%u, js_state=0x%x)\n",
                            js, s->js_queued[js], s->job_js_state);
                }
            } else {
                s->job_js_state &= ~(1U << (js + 16));
                s->job_js_state |= (1U << js);   /* HEAD active */
            }
            if (getenv("TCC8031_MALI_PARSE") || getenv("TCC8031_MALI_LOG")) {
                uint64_t head = ((uint64_t)s->js_head_next_hi[js] << 32) |
                                s->js_head_next_lo[js];
                mali_parse_job_chain(s, js, head);
            }
            if (getenv("TCC8031_MALI_LOG")) {
                fprintf(stderr, "[mali] JS%d COMMAND_NEXT=START -> schedule "
                        "done (js_status=ACTIVE)\n", js);
            }
            /* Delay the done interrupt.  The driver's job-submission path sets
             * atom->gpu_rb_state = KBASE_ATOM_GPU_RB_SUBMITTED *after*
             * kbase_job_hw_submit() returns, so a done interrupt that fires
             * inside the COMMAND_NEXT=START write is seen with
             * nr_atoms_submitted == 0 and reported as "Spurious interrupt on
             * slot 1".  A small delay (virtual time) lets the driver finish
             * submitting before the job "completes".  Tuned via
             * TCC8031_MALI_JOB_DELAY_MS (default 500 ms). */
            /* Keep this well under the driver's 100 ms soft-stop tick
             * (JS_SOFT_STOP_TICKS=1): the driver writes JS_COMMAND=SOFT_STOP
             * to a slot that has run for 100 ms without completing, and a
             * soft-stopped job (JS_STATUS=STOPPED) is not retired as done ->
             * 5 s later "Job Hard-Stopped".  A real finish takes far less
             * than one tick, so default to 20 ms. */
            if (!was_pending) {
                uint64_t delay_ns = 20 * 1000000ULL;   /* 20 ms default */
                const char *d = getenv("TCC8031_MALI_JOB_DELAY_MS");
                if (d) {
                    delay_ns = (uint64_t)strtoull(d, NULL, 10) * 1000000ULL;
                }
                timer_mod(s->job_timer,
                          qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + delay_ns);
            }
        }
        break;
    case MALI_JS0_BASE + MALI_JS_COMMAND:
    case MALI_JS1_BASE + MALI_JS_COMMAND:
    case MALI_JS2_BASE + MALI_JS_COMMAND:
        /* JS_COMMAND (current command): the driver writes SOFT_STOP (2,
         * 4/6) or HARD_STOP (3, 5/7) when it wants the running job to stop
         * (timeslice/context switch or timeout).  Real hardware stops the
         * job promptly, sets JS_STATUS to STOPPED (soft) / TERMINATED (hard)
         * and raises the slot's done interrupt so kbase_job_done() can
         * retire it.  Only "cancel + idle" (the old model) left the job
         * forever running -> 5 s "Job Hard-Stopped" watchdog. */
        {
            int js = (addr - MALI_JS0_BASE) / MALI_JS_STRIDE;
            unsigned cmd = (unsigned)val & 0x7U;
            int is_hard = (cmd & 1U) ? 1 : 0;   /* 3/5/7 hard, 2/4/6 soft */
            if (getenv("TCC8031_MALI_LOG")) {
                fprintf(stderr, "[mali] JS%d COMMAND=0x%x (%s)\n",
                        js, (unsigned)val, is_hard ? "hard-stop" : "soft-stop");
            }
            if (s->pending_mask & (1U << js)) {
                s->pending_mask &= ~(1U << js);
                s->js_queued[js] = 0;
                if (!s->pending_mask) {
                    timer_del(s->job_timer);   /* stop beats the done timer */
                }
                s->js_status[js] = is_hard ? MALI_JS_STATUS_TERMINATED
                                           : MALI_JS_STATUS_STOPPED;
                s->job_js_state &= ~((1U << js) | (1U << (js + 16)));
                s->job_rawstat |= MALI_JS_DONE(js);
                if (s->irq_job) {
                    qemu_set_irq(s->irq_job,
                                 (s->job_rawstat & s->job_mask) ? 1 : 0);
                }
            } else {
                s->js_status[js] = is_hard ? MALI_JS_STATUS_TERMINATED
                                           : MALI_JS_STATUS_STOPPED;
            }
        }
        break;
    default:
        if (getenv("TCC8031_MALI_MMU_LOG") && addr >= 0x2000 && addr < 0x3000) {
            static int mmu_wlog;
            if (mmu_wlog++ < 20000) {
                fprintf(stderr, "[mali] W MMU reg=0x%lx val=0x%x\n",
                        (unsigned long)addr, (unsigned)val);
            }
        }
        if (getenv("TCC8031_MALI_LOG") && addr >= 0x800 && addr < 0x2000) {
            fprintf(stderr, "[mali] W reg=0x%lx val=0x%x (unhandled)\n",
                    (unsigned long)addr, (unsigned)val);
        }
        break;
    }
}

static const MemoryRegionOps tcc8031_mali_ops = {
    .read = tcc8031_mali_read,
    .write = tcc8031_mali_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

/* Pin controller / GPIO (telechips,tcc803x-pinctrl @ 0x14200000 + 0x14800800).
 * The goodix-ts touchscreen toggles its reset GPIO (irq_gpio=128) every ~2.6s in
 * its "Reset IC" loop; with the pinctrl unmapped, GPIO reads return 0xffffffff
 * and the driver busy-waits on a spinlock on the single core, starving init.
 * Map both reg segments so GPIO/PAD reads return 0 (idle). */
#define TCC8031_PINCTRL_BASE     0x14200000ULL
#define TCC8031_PINCTRL_SIZE     0x300
#define TCC8031_PINCTRL_BASE2    0x14800800ULL
#define TCC8031_PINCTRL_SIZE2    0x100

static uint64_t tcc8031_pinctrl_read(void *opaque, hwaddr addr, unsigned size)
{
    (void)opaque;
    (void)addr;
    (void)size;
    return 0;
}

static void tcc8031_pinctrl_write(void *opaque, hwaddr addr, uint64_t val,
                                  unsigned size)
{
    (void)opaque;
    (void)addr;
    (void)val;
    (void)size;
}

static const MemoryRegionOps tcc8031_pinctrl_ops = {
    .read = tcc8031_pinctrl_read,
    .write = tcc8031_pinctrl_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

/* VIOC display subsystem (telechips,vioc_disp @ 0x12000000, reg windows of
 * 0x100 per channel: disp0=0x12000000, disp1=0x12000100, disp2=0x12000200).
 *
 * The TCC8031 fb driver's pan_display path (verified by disassembling
 * tca_fb_pan_display @ 0xc05f16d8):
 *   1. write 0x3f to disp0+0x50 (W1C interrupt status: clears all 6 bits)
 *   2. priv->done (priv+0xd0) = 0, then wait on the completion at priv+0xb8
 *   3. the display IRQ handler (0xc05ed190, registered on the shared VIOC
 *      SPI 119) reads disp0+0x50 & 0x3f; if bit 3 (0x08, frame done) is set
 *      it clears it, sets priv->done = 1 and calls complete().
 *      It also consumes bits 0x10 (cleared, wakes priv+0xec) and 0x20.
 * Without any IRQ the waiter always times out with
 * "tcc_setup_interrupt timed_out!!".
 *
 * Model: status register at disp+0x50 is W1C.  A write of 0x3f (pan_display
 * arming a new frame) schedules a frame-done event a few ms later, which
 * sets bits 0x08|0x10|0x20 and raises the shared VIOC IRQ line (SPI 119).
 * The ISR's clear writes drop the line again.  All other disp registers
 * behave like the previously-unmapped window (read 0xffffffff, writes
 * ignored) to keep the rest of the driver's probe sequence unchanged. */
#define TCC8031_VIOC_DISP_BASE    0x12000000ULL
#define TCC8031_VIOC_DISP_SIZE    0x400
/* The same region also holds the RDMA channel 0 block (0x12000400..0x4ff),
 * whose BASE register is the scanout physical address of the framebuffer. */
#define TCC8031_VIOC_MAP_SIZE     0x500
#define VIOC_RDMA0_OFF            0x400
#define VIOC_RDMA_SIZE_OFF        0x008  /* w in [12:0], h in [28:16] */
#define VIOC_RDMA_BASE_OFF        0x00C  /* scanout physical address */
#define TCC8031_VIOC_DISP_IRQ     119          /* dts: <0 0x77 4>, shared */
#define VIOC_DISP_IRQ_STATUS      0x50         /* per channel, W1C, bits 0..5 */
#define VIOC_IRQ_FRAME_DONE       0x08         /* bit 3: frame done */
#define VIOC_IRQ_FRAME_BITS       (0x08 | 0x10 | 0x20)

/* Shared-memory scanout publication (TCC8031_FB_SHM=<name>): QEMU copies the
 * RDMA scanout buffer into a named shared memory object that a host-side
 * viewer (qemu_work/tcc8031_host.py) maps and displays.  Layout: one 4096-byte
 * header page followed by width*height*4 bytes of BGRX pixels.  The header's
 * seq is odd while a frame is being written and even when it is stable, so a
 * lock-free reader can detect torn frames. */
#define TCC8031_FB_SHM_MAGIC      0x46434354U  /* "TCCF" little-endian */
#define TCC8031_FB_SHM_HDR        4096
#define TCC8031_FB_SHM_MAX_W      4096
#define TCC8031_FB_SHM_MAX_H      4096
#define TCC8031_FB_SHM_SIZE       \
    (TCC8031_FB_SHM_HDR + (size_t)TCC8031_FB_SHM_MAX_W * TCC8031_FB_SHM_MAX_H * 4)
#define TCC8031_FB_SHM_FMT_BGRX   0

typedef struct TCC8031FbShmHdr {
    uint32_t magic;             /* TCC8031_FB_SHM_MAGIC once written */
    uint32_t version;           /* 1 */
    uint32_t seq;               /* odd: writing, even: stable */
    uint32_t width;
    uint32_t height;
    uint32_t stride;            /* bytes per row */
    uint32_t format;            /* TCC8031_FB_SHM_FMT_BGRX */
    uint32_t pushes;            /* total frames published */
    uint64_t ts_ns;             /* QEMU_CLOCK_REALTIME at publish */
} TCC8031FbShmHdr;

typedef struct TCC8031ViocState {
    uint32_t regs[TCC8031_VIOC_DISP_SIZE / 4];
    uint32_t int_status;        /* disp0+0x50 status bits */
    qemu_irq irq_disp;          /* shared VIOC SPI 119 */
    QEMUTimer *frame_timer;
    QEMUTimer *dump_timer;      /* optional periodic scanout capture */
    /* RDMA channel 0 (0x12000400..0x120004ff): the fb driver programs
     * image size (+0x08) and scanout base address (+0x0c) here. */
    uint32_t rdma_regs[0x100 / 4];
    uint32_t fb_pa;             /* last RDMA base address written */
    uint32_t fb_w, fb_h;        /* last RDMA image size written */
    uint32_t fb_dump_count;
    uint64_t last_dump_ns;
    size_t last_nz;             /* non-black pixel count of the last dump */
    uint8_t *dump_buf;
    size_t dump_buf_size;
    uint8_t *prev_buf;          /* previous snapshot, for change detection */
    size_t prev_size;
    int have_prev;
    int testpat_done;           /* TCC8031_FB_TESTPATTERN injected once */
    void *shm;                  /* shared-memory scanout (header + pixels) */
    size_t shm_size;
    uint32_t shm_pushes;
    int shm_failed;
} TCC8031ViocState;

static TCC8031ViocState tcc8031_vioc_state;

/* Copy the scanout buffer out of guest RAM and write it as a binary PPM
 * (P6, 8-bit RGB) so the guest's display output can be inspected offline.
 * Pixel format is the TCC fb driver's 32bpp mode: little-endian
 * [B, G, R, X] in memory.  Rate-limited and capped in size; only active when
 * TCC8031_FB_DUMP=<output.ppm> is set. */
/* Capture self-test: with TCC8031_FB_TESTPATTERN=1, synthesise a gradient in
 * guest RAM the first time a frame is captured, and again whenever the guest
 * has cleared the scanout buffer back to all-zero (the fb driver's
 * clear-screen does that during boot).  The frame then goes through the
 * normal readback / shm / PPM paths.  The image is synthetic (GPU
 * rasterisation is a stub), not guest-rendered.  Called with the buffer
 * already read from guest RAM; may rewrite both buf and guest RAM. */
static void tcc8031_vioc_testpattern(TCC8031ViocState *s, uint32_t w,
                                     uint32_t h, uint32_t pa, uint8_t *buf,
                                     size_t nbytes)
{
    int inject;
    size_t k;

    if (!getenv("TCC8031_FB_TESTPATTERN")) {
        return;
    }
    inject = !s->testpat_done;
    if (!inject) {
        inject = 1;
        for (k = 0; k < nbytes; k++) {
            if (buf[k]) {
                inject = 0;
                break;
            }
        }
    }
    if (!inject) {
        return;
    }
    s->testpat_done = 1;
    for (uint32_t y = 0; y < h; y++) {
        uint8_t *row = buf + (size_t)y * w * 4;
        for (uint32_t x = 0; x < w; x++) {
            row[x * 4 + 0] = (uint8_t)(x * 255 / (w ? w - 1 : 1));
            row[x * 4 + 1] = (uint8_t)(y * 255 / (h ? h - 1 : 1));
            row[x * 4 + 2] = (uint8_t)((x + y) & 0xff);
            row[x * 4 + 3] = 0xff;
        }
    }
    address_space_write(&address_space_memory, pa, MEMTXATTRS_UNSPECIFIED,
                        buf, nbytes);
    if (getenv("TCC8031_VIOC_LOG")) {
        fprintf(stderr, "[vioc] TESTPATTERN injected %ux%u @0x%x\n", w, h, pa);
    }
}

/* Map the shared-memory scanout object named by TCC8031_FB_SHM.  Creates it
 * if missing, opens the existing object otherwise (both sides always use
 * TCC8031_FB_SHM_SIZE).  The handle is intentionally kept open for the life
 * of the process. */
static void *tcc8031_vioc_shm_map(void)
{
    const char *name = getenv("TCC8031_FB_SHM");
    void *p = NULL;

    if (!name || !*name) {
        return NULL;
    }
#ifdef _WIN32
    {
        HANDLE h = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL,
                                      PAGE_READWRITE,
                                      (DWORD)((uint64_t)TCC8031_FB_SHM_SIZE >> 32),
                                      (DWORD)((uint64_t)TCC8031_FB_SHM_SIZE &
                                              0xffffffffu),
                                      name);
        if (!h) {
            fprintf(stderr, "[vioc] CreateFileMappingA(%s) failed: %lu\n",
                    name, (unsigned long)GetLastError());
            return NULL;
        }
        p = MapViewOfFile(h, FILE_MAP_ALL_ACCESS, 0, 0, TCC8031_FB_SHM_SIZE);
        if (!p) {
            fprintf(stderr, "[vioc] MapViewOfFile(%s) failed: %lu\n",
                    name, (unsigned long)GetLastError());
            CloseHandle(h);
            return NULL;
        }
    }
#else
    {
        int fd = shm_open(name, O_CREAT | O_RDWR, 0666);
        if (fd < 0) {
            fprintf(stderr, "[vioc] shm_open(%s) failed\n", name);
            return NULL;
        }
        if (ftruncate(fd, TCC8031_FB_SHM_SIZE) != 0) {
            fprintf(stderr, "[vioc] ftruncate(%s) failed\n", name);
            close(fd);
            return NULL;
        }
        p = mmap(NULL, TCC8031_FB_SHM_SIZE, PROT_READ | PROT_WRITE,
                 MAP_SHARED, fd, 0);
        close(fd);
        if (p == MAP_FAILED) {
            fprintf(stderr, "[vioc] mmap(%s) failed\n", name);
            p = NULL;
        }
    }
#endif
    if (p && getenv("TCC8031_VIOC_LOG")) {
        fprintf(stderr, "[vioc] FB_SHM %s mapped (%zu bytes)\n", name,
                (size_t)TCC8031_FB_SHM_SIZE);
    }
    return p;
}

/* Publish the current scanout buffer to host-side shared memory every time a
 * frame completes, so a desktop window can show the guest display live.  The
 * sequence protocol: seq becomes odd before the pixel copy and even again
 * after the header is final; the reader skips odd/unstable snapshots. */
/* Debug knob for the "software UI" experiment: when TCC8031_FB_PA_FILE names a
 * host text file containing a hex address, the scanout snapshot is taken from
 * that guest physical address instead of the RDMA base the guest programmed.
 * The host side rewrites that file while the VM runs to sweep candidate
 * buffer addresses (e.g. the launcher's CPU-rendered layer buffer). */
static uint32_t tcc8031_vioc_forced_pa(void)
{
    const char *path = getenv("TCC8031_FB_PA_FILE");
    FILE *f;
    char line[64];
    unsigned long long v;

    if (!path || !*path) {
        return 0;
    }
    f = fopen(path, "rb");
    if (!f) {
        return 0;
    }
    if (!fgets(line, sizeof(line), f)) {
        fclose(f);
        return 0;
    }
    fclose(f);
    v = strtoull(line, NULL, 0);
    if (v == 0 || v > 0xffffffffULL) {
        return 0;
    }
    return (uint32_t)v;
}

static void tcc8031_vioc_present(TCC8031ViocState *s, const char *why)
{
    uint32_t w = s->fb_w, h = s->fb_h, pa = s->fb_pa;
    uint32_t forced = tcc8031_vioc_forced_pa();
    size_t nbytes;
    TCC8031FbShmHdr *hdr;
    uint32_t seq;

    if (forced) {
        pa = forced;
    }
    if (!getenv("TCC8031_FB_SHM") || s->shm_failed || !pa || !w || !h) {
        return;
    }
    if (w > TCC8031_FB_SHM_MAX_W || h > TCC8031_FB_SHM_MAX_H) {
        return;
    }
    if (!s->shm) {
        s->shm = tcc8031_vioc_shm_map();
        if (!s->shm) {
            s->shm_failed = 1;
            return;
        }
        s->shm_size = TCC8031_FB_SHM_SIZE;
    }
    nbytes = (size_t)w * h * 4;
    if (s->dump_buf_size < nbytes) {
        s->dump_buf = g_realloc(s->dump_buf, nbytes);
        s->dump_buf_size = nbytes;
    }
    address_space_read(&address_space_memory, pa, MEMTXATTRS_UNSPECIFIED,
                       s->dump_buf, nbytes);
    tcc8031_vioc_testpattern(s, w, h, pa, s->dump_buf, nbytes);

    hdr = (TCC8031FbShmHdr *)s->shm;
    seq = hdr->seq;
    if (seq & 1) {
        seq++;
    }
    hdr->seq = seq + 1;          /* odd: copy in progress */
    __sync_synchronize();
    memcpy((uint8_t *)s->shm + TCC8031_FB_SHM_HDR, s->dump_buf, nbytes);
    hdr->magic = TCC8031_FB_SHM_MAGIC;
    hdr->version = 1;
    hdr->width = w;
    hdr->height = h;
    hdr->stride = w * 4;
    hdr->format = TCC8031_FB_SHM_FMT_BGRX;
    hdr->pushes = ++s->shm_pushes;
    hdr->ts_ns = (uint64_t)qemu_clock_get_ns(QEMU_CLOCK_REALTIME);
    __sync_synchronize();
    hdr->seq = seq + 2;          /* even: frame stable */
    if (getenv("TCC8031_VIOC_LOG")) {
        fprintf(stderr, "[vioc] shm push #%u %ux%u pa=0x%x (%s)\n",
                s->shm_pushes, w, h, pa, why);
    }
}

#define TCC8031_FB_MAX_PIXELS  (4096 * 4096)

static void tcc8031_vioc_fb_dump(TCC8031ViocState *s, const char *why)
{
    const char *path = getenv("TCC8031_FB_DUMP");
    uint32_t w = s->fb_w, h = s->fb_h, pa = s->fb_pa;
    uint64_t now = qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);
    size_t nbytes, px, i;
    uint8_t *rgb;
    FILE *fp;

    if (!path || !pa || !w || !h) {
        return;
    }
    if (w > 4096 || h > 4096 || (uint64_t)w * h > TCC8031_FB_MAX_PIXELS) {
        return;
    }
    /* At most one dump per 250 ms of virtual time. */
    if (now - s->last_dump_ns < 250 * 1000000ULL) {
        return;
    }
    nbytes = (size_t)w * h * 4;
    if (s->dump_buf_size < nbytes) {
        s->dump_buf = g_realloc(s->dump_buf, nbytes);
        s->dump_buf_size = nbytes;
    }
    address_space_read(&address_space_memory, pa, MEMTXATTRS_UNSPECIFIED,
                       s->dump_buf, nbytes);
    tcc8031_vioc_testpattern(s, w, h, pa, s->dump_buf, nbytes);
    /* Cheap change detection: a static screen (or an all-zero buffer, which
     * is what happens while GPU rasterisation is still a stub) should not
     * cost a PPM conversion + disk write on every frame. */
    if (s->have_prev && s->prev_size == nbytes &&
        memcmp(s->prev_buf, s->dump_buf, nbytes) == 0) {
        s->last_dump_ns = now;
        return;
    }
    if (s->prev_size != nbytes) {
        s->prev_buf = g_realloc(s->prev_buf, nbytes);
        s->prev_size = nbytes;
    }
    memcpy(s->prev_buf, s->dump_buf, nbytes);
    s->have_prev = 1;
    px = (size_t)w * h;
    rgb = g_malloc(px * 3);
    {
        size_t nz = 0;
        for (i = 0; i < px; i++) {
            rgb[i * 3 + 0] = s->dump_buf[i * 4 + 2];   /* R */
            rgb[i * 3 + 1] = s->dump_buf[i * 4 + 1];   /* G */
            rgb[i * 3 + 2] = s->dump_buf[i * 4 + 0];   /* B */
            if (s->dump_buf[i * 4 + 0] | s->dump_buf[i * 4 + 1] |
                s->dump_buf[i * 4 + 2] | s->dump_buf[i * 4 + 3]) {
                nz++;
            }
        }
        s->last_nz = nz;
    }
    fp = fopen(path, "wb");
    if (fp) {
        fprintf(fp, "P6\n%u %u\n255\n", w, h);
        fwrite(rgb, 1, px * 3, fp);
        fclose(fp);
        s->fb_dump_count++;
        s->last_dump_ns = now;
        if (getenv("TCC8031_VIOC_LOG")) {
            fprintf(stderr, "[vioc] fb dump #%u %ux%u pa=0x%x nz=%zu (%s)\n",
                    s->fb_dump_count, w, h, pa, s->last_nz, why);
        }
    }
    g_free(rgb);
}

/* Debug knob: when the host creates the (empty) file named by
 * TCC8031_RAM_DUMP_REQ, write a snapshot of guest RAM (TCC8031_RAM_BASE ..
 * +TCC8031_RAM_SIZE) to <req>.tmp and rename it to <req>, once per run.
 * Used by the software-UI investigation to inspect guest buffers offline.
 * File offset 0 corresponds to guest physical address TCC8031_RAM_BASE. */
static void tcc8031_ram_dump_check(void)
{
    const char *req = getenv("TCC8031_RAM_DUMP_REQ");
    static int dumping, done;
    FILE *f;
    char *tmp;
    uint8_t *buf;
    uint64_t off;
    const uint64_t chunk = 8 * 1024 * 1024;

    if (dumping || done || !req || !*req) {
        return;
    }
    f = fopen(req, "rb");
    if (!f) {
        return;
    }
    fclose(f);
    dumping = 1;
    tmp = g_strdup_printf("%s.tmp", req);
    f = fopen(tmp, "wb");
    if (!f) {
        fprintf(stderr, "[ramdump] cannot create %s\n", tmp);
        g_free(tmp);
        done = 1;
        dumping = 0;
        return;
    }
    buf = g_malloc(chunk);
    for (off = 0; off < tcc8031_ram_size; off += chunk) {
        size_t n = (size_t)MIN(chunk, tcc8031_ram_size - off);
        address_space_read(&address_space_memory, TCC8031_RAM_BASE + off,
                           MEMTXATTRS_UNSPECIFIED, buf, n);
        if (fwrite(buf, 1, n, f) != n) {
            fprintf(stderr, "[ramdump] write failed at 0x%llx\n",
                    (unsigned long long)off);
            break;
        }
        if ((off & 0x1fffffffULL) == 0) {
            fprintf(stderr, "[ramdump] 0x%llx\n", (unsigned long long)off);
            fflush(stderr);
        }
    }
    fclose(f);
    g_free(buf);
    remove(req);
    rename(tmp, req);
    g_free(tmp);
    fprintf(stderr, "[ramdump] done -> %s\n", req);
    dumping = 0;
    done = 1;
}

/* Optional periodic capture: when TCC8031_FB_DUMP is set, snapshot the RDMA
 * scanout buffer every TCC8031_FB_PERIOD_MS (default 1000).  This guarantees
 * a frame is captured even when the display is static (no pan_display calls)
 * and makes post-boot CPU paint tests visible.  fb_dump's own change
 * detection keeps the cost at one memcmp when nothing changed. */
static void tcc8031_vioc_dump_periodic_cb(void *opaque)
{
    TCC8031ViocState *s = opaque;
    uint64_t period_ns = 1000 * 1000000ULL;
    const char *p = getenv("TCC8031_FB_PERIOD_MS");

    if (p) {
        period_ns = (uint64_t)strtoull(p, NULL, 10) * 1000000ULL;
        if (period_ns < 50 * 1000000ULL) {
            period_ns = 50 * 1000000ULL;
        }
    }
    tcc8031_vioc_present(s, "periodic");
    tcc8031_vioc_fb_dump(s, "periodic");
    tcc8031_ram_dump_check();
    timer_mod(s->dump_timer, qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + period_ns);
}

static void tcc8031_vioc_update_irq(TCC8031ViocState *s)
{
    if (s->irq_disp) {
        qemu_set_irq(s->irq_disp, s->int_status != 0);
    }
}

static void tcc8031_vioc_frame_done_cb(void *opaque)
{
    TCC8031ViocState *s = opaque;

    s->int_status |= VIOC_IRQ_FRAME_BITS;
    if (getenv("TCC8031_VIOC_LOG")) {
        fprintf(stderr, "[vioc] frame done -> status=0x%x irq up\n",
                s->int_status);
    }
    tcc8031_vioc_update_irq(s);
    /* Publish the scanout buffer AFTER the interrupt is raised: copying and
     * converting a 1920x720 frame takes milliseconds, and the guest's
     * pan_display wait loop must not be delayed by debug output. */
    tcc8031_vioc_present(s, "frame-done");
    tcc8031_vioc_fb_dump(s, "frame-done");
}

static uint64_t tcc8031_vioc_read(void *opaque, hwaddr addr, unsigned size)
{
    TCC8031ViocState *s = opaque;

    if (addr == VIOC_DISP_IRQ_STATUS) {
        uint64_t v = s->int_status;
        if (getenv("TCC8031_VIOC_LOG")) {
            fprintf(stderr, "[vioc] R status=0x%x\n", (unsigned)v);
        }
        return v;
    }
    if (addr >= VIOC_RDMA0_OFF && addr < VIOC_RDMA0_OFF + 0x100) {
        uint32_t off = addr - VIOC_RDMA0_OFF;
        /* +0x00 (control/status) and +0x20 are read-modify-written by the
         * driver; they returned 0xffffffff when the window was unmapped and
         * the driver's flow depends on that, so keep it.  Every other RDMA
         * register returns what was written. */
        if (off == 0x00 || off == 0x20) {
            return 0xffffffffU;
        }
        return s->rdma_regs[off >> 2];
    }
    if (addr < sizeof(s->regs)) {
        return s->regs[addr >> 2];
    }
    return 0xffffffffU;
}

static void tcc8031_vioc_write(void *opaque, hwaddr addr, uint64_t val,
                               unsigned size)
{
    TCC8031ViocState *s = opaque;

    if (addr >= VIOC_RDMA0_OFF && addr < VIOC_RDMA0_OFF + 0x100) {
        uint32_t off = addr - VIOC_RDMA0_OFF;
        s->rdma_regs[off >> 2] = (uint32_t)val;
        if (off == VIOC_RDMA_SIZE_OFF) {
            s->fb_w = (uint32_t)val & 0x1fff;
            s->fb_h = ((uint32_t)val >> 16) & 0x1fff;
            if (getenv("TCC8031_VIOC_LOG")) {
                fprintf(stderr, "[vioc] RDMA size %ux%u (raw=0x%x)\n",
                        s->fb_w, s->fb_h, (unsigned)val);
            }
        } else if (off == VIOC_RDMA_BASE_OFF) {
            s->fb_pa = (uint32_t)val;
            if (getenv("TCC8031_VIOC_LOG")) {
                fprintf(stderr, "[vioc] RDMA base pa=0x%x\n", s->fb_pa);
            }
            tcc8031_vioc_present(s, "rdma-base");
            tcc8031_vioc_fb_dump(s, "rdma-base");
        }
        return;
    }
    if (addr == VIOC_DISP_IRQ_STATUS) {
        uint32_t clr = (uint32_t)val & 0x3f;
        if (getenv("TCC8031_VIOC_LOG")) {
            fprintf(stderr, "[vioc] W status write val=0x%x (clr=0x%x)\n",
                    (unsigned)val, clr);
        }
        s->int_status &= ~clr;
        tcc8031_vioc_update_irq(s);
        /* pan_display clears all six bits right before waiting for the
         * frame-done interrupt: arm the deferred frame-done event. */
        if (clr == 0x3f) {
            /* Frame-done delay.  The driver does: write 0x3f -> clear its
             * "done" flag -> wait on completion (~60 ms timeout).  The IRQ
             * must arrive AFTER it starts waiting; a delay that is too short
             * (2-5 ms) can expire while the host has the vCPU preempted for
             * a few ms, firing the ISR before the wait so the completion is
             * lost and the driver reports tcc_setup_interrupt timed_out.
             * Real hardware takes ~16.7 ms (60 Hz); 10 ms stays well below
             * the driver timeout and above typical host scheduling jitter. */
            uint64_t delay_ns = 10 * 1000000ULL;
            const char *d = getenv("TCC8031_VIOC_FRAME_DELAY_MS");
            if (d) {
                delay_ns = (uint64_t)strtoull(d, NULL, 10) * 1000000ULL;
            }
            timer_mod(s->frame_timer,
                      qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + delay_ns);
        }
        return;
    }
    if (addr < sizeof(s->regs)) {
        s->regs[addr >> 2] = (uint32_t)val;
    }
}

static const MemoryRegionOps tcc8031_vioc_ops = {
    .read = tcc8031_vioc_read,
    .write = tcc8031_vioc_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

/* Diagnostic probe: catch every physical MMIO access that falls outside all
 * mapped regions (RAM + modelled peripherals), logging the physical address
 * and the guest PC that issued it.  This lets us resolve the ioremap'd virtual
 * address of a driver's spinlock (e.g. 0xf0938000) straight to its physical
 * address without having to walk the guest's LPAE page tables by hand.
 * Enabled only when TCC8031_MMIO_LOG=<path> is set. */
static FILE *tcc8031_unmapped_fp;
static uint64_t tcc8031_unmapped_count;
#define TCC8031_UNMAPPED_LOG_CAP 200000

static uint64_t tcc8031_unmapped_read(void *opaque, hwaddr addr, unsigned size)
{
    static bool v2p_done;
    static bool v2p_target_ok;
    (void)opaque;
    if (tcc8031_unmapped_fp && tcc8031_unmapped_count < TCC8031_UNMAPPED_LOG_CAP) {
        uint64_t pc = current_cpu ? (uint64_t)current_cpu->cc->get_pc(current_cpu) : 0;
        fprintf(tcc8031_unmapped_fp, "R pc=0x%08" PRIx64 " pa=0x%08" HWADDR_PRIx
                " sz=%u\n", pc, addr, size);
        if (current_cpu && pc >= 0xc0000000ULL) {
            if (!v2p_done) {
                static const vaddr vas[] = {
                    0xf0938000ULL, 0xf0938030ULL, 0xf084d000ULL,
                    0xc0008000ULL, 0xc06fb518ULL
                };
                v2p_done = true;
                for (unsigned i = 0; i < ARRAY_SIZE(vas); i++) {
                    TranslateForDebugResult res = {};
                    bool ok = cpu_translate_for_debug(current_cpu, vas[i], &res);
                    fprintf(tcc8031_unmapped_fp,
                            "V2P va=0x%08" PRIx64 " -> %s pa=0x%08" HWADDR_PRIx
                            " lg=%u\n", vas[i], ok ? "ok" : "FAIL",
                            res.physaddr, res.lg_page_size);
                }
            }
            if (!v2p_target_ok && (tcc8031_unmapped_count % 100 == 0)) {
                TranslateForDebugResult res = {};
                bool ok = cpu_translate_for_debug(current_cpu, 0xf0938000ULL, &res);
                if (ok) {
                    v2p_target_ok = true;
                    fprintf(tcc8031_unmapped_fp,
                            "V2P-LATE va=0xf0938000 -> ok pa=0x%08" HWADDR_PRIx
                            " (at pc=0x%08" PRIx64 ", count=%" PRIu64 ")\n",
                            res.physaddr, pc, tcc8031_unmapped_count);
                }
            }
        }
        tcc8031_unmapped_count++;
    }
    return ~(uint64_t)0;
}

static void tcc8031_unmapped_write(void *opaque, hwaddr addr, uint64_t val,
                                   unsigned size)
{
    (void)opaque;
    if (tcc8031_unmapped_fp && tcc8031_unmapped_count < TCC8031_UNMAPPED_LOG_CAP) {
        uint64_t pc = current_cpu ? (uint64_t)current_cpu->cc->get_pc(current_cpu) : 0;
        fprintf(tcc8031_unmapped_fp, "W pc=0x%08" PRIx64 " pa=0x%08" HWADDR_PRIx
                " sz=%u val=0x%08" PRIx64 "\n", pc, addr, size, val);
        tcc8031_unmapped_count++;
    }
}

static const MemoryRegionOps tcc8031_unmapped_ops = {
    .read = tcc8031_unmapped_read,
    .write = tcc8031_unmapped_write,
    .endianness = DEVICE_NATIVE_ENDIAN,
};

static void tcc8031_install_unmapped_probe(MemoryRegion *sysmem)
{
    const char *path = getenv("TCC8031_MMIO_LOG");
    MemoryRegion *mr;
    FILE *fp;

    if (!path) {
        return;
    }
    fp = fopen(path, "w");
    if (!fp) {
        return;
    }
    setvbuf(fp, NULL, _IOLBF, 0);
    fprintf(fp, "# TCC8031 unmapped MMIO probe\n");
    tcc8031_unmapped_fp = fp;
    mr = g_new(MemoryRegion, 1);
    memory_region_init_io(mr, NULL, &tcc8031_unmapped_ops, NULL,
                          "tcc8031.unmapped", 0x100000000ULL);
    memory_region_add_subregion_overlap(sysmem, 0, mr, -1000);
}

/* Wire each CPU's generic-timer and PMU outputs to the GIC PPIs, and the
 * GIC's IRQ/FIQ/VIRQ/VFIQ outputs back to each CPU. */
static void tcc8031_connect_ppis(TCC8031MachineState *tms)
{
    MachineState *ms = MACHINE(tms);
    SysBusDevice *gicbusdev = SYS_BUS_DEVICE(tms->gic);
    unsigned int smp_cpus = ms->smp.cpus;

    for (int i = 0; i < smp_cpus; i++) {
        DeviceState *cpudev = DEVICE(qemu_get_cpu(i));
        int intidbase = TCC8031_NUM_IRQS + i * GIC_INTERNAL;

        /* generic timer PPI wiring (phys/virt/hyp/sec) */
        const int timer_irq[] = {
            [GTIMER_PHYS] = ARCH_TIMER_NS_EL1_IRQ,
            [GTIMER_VIRT] = ARCH_TIMER_VIRT_IRQ,
            [GTIMER_HYP]  = ARCH_TIMER_NS_EL2_IRQ,
            [GTIMER_SEC]  = ARCH_TIMER_S_EL1_IRQ,
        };

        for (unsigned irq = 0; irq < ARRAY_SIZE(timer_irq); irq++) {
            if (i > 0 && getenv("TCC8031_NO_TIMER_PPI1")) {
                break;
            }
            qdev_connect_gpio_out(cpudev, irq,
                                  qdev_get_gpio_in(tms->gic,
                                                   intidbase + timer_irq[irq]));
        }

        sysbus_connect_irq(gicbusdev, i,
                           qdev_get_gpio_in(cpudev, ARM_CPU_IRQ));
        sysbus_connect_irq(gicbusdev, i + smp_cpus,
                           qdev_get_gpio_in(cpudev, ARM_CPU_FIQ));
        sysbus_connect_irq(gicbusdev, i + 2 * smp_cpus,
                           qdev_get_gpio_in(cpudev, ARM_CPU_VIRQ));
        sysbus_connect_irq(gicbusdev, i + 3 * smp_cpus,
                           qdev_get_gpio_in(cpudev, ARM_CPU_VFIQ));
    }
}

static void tcc8031_init(MachineState *machine)
{
    TCC8031MachineState *tms = TCC8031_MACHINE(machine);
    MemoryRegion *sysmem = get_system_memory();
    /* Make trace output visible immediately when stderr is a file/pipe
     * (UCRT defaults to block buffering there, which hides diagnostics of a
     * run that is cut short). */
    setvbuf(stderr, NULL, _IONBF, 0);
    DeviceState *dev;
    SysBusDevice *s;
    unsigned int smp_cpus = machine->smp.cpus;
    int n;

    /* Zero the boot info so unset fields (e.g. firmware_loaded) are false
     * rather than uninitialised garbage. */
    memset(&tms->bootinfo, 0, sizeof(tms->bootinfo));

    if (getenv("TCC8031_GIC_WATCHDOG")) {
        tcc8031_gic_wd_timer = timer_new_ns(QEMU_CLOCK_VIRTUAL,
                                            tcc8031_gic_watchdog, NULL);
        timer_mod(tcc8031_gic_wd_timer, qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) +
                  20 * 1000000ULL);
    }

    /* RAM */
    tcc8031_ram_size = machine->ram_size;
    memory_region_add_subregion(sysmem, TCC8031_RAM_BASE, machine->ram);
    tcc8031_install_unmapped_probe(sysmem);

    /* Create the CPUs first (required before GIC/PPI wiring).  Each CPU
     * gets a distinct MPIDR affinity so PSCI CPU_ON can target it and
     * bring up the secondary cores. */
    for (n = 0; n < smp_cpus; n++) {
        Object *cpuobj = object_new(machine->cpu_type);
        CPUState *cs = CPU(cpuobj);

        cs->cpu_index = n;
        object_property_set_int(cpuobj, "mp-affinity", n, &error_abort);
        object_property_set_link(cpuobj, "memory", OBJECT(sysmem),
                                 &error_abort);
        qdev_realize(DEVICE(cpuobj), NULL, &error_fatal);
        object_unref(cpuobj);
    }

    /* GIC-400 (GICv2) */
    tms->gic = qdev_new("arm_gic");
    qdev_prop_set_uint32(tms->gic, "revision", 2);
    qdev_prop_set_uint32(tms->gic, "num-cpu", smp_cpus);
    qdev_prop_set_uint32(tms->gic, "num-irq", TCC8031_NUM_IRQS + 32);
    s = SYS_BUS_DEVICE(tms->gic);
    sysbus_realize_and_unref(s, &error_fatal);
    sysbus_mmio_map(s, 0, TCC8031_GIC_DIST_BASE);
    sysbus_mmio_map(s, 1, TCC8031_GIC_CPU_BASE);
    tcc8031_connect_ppis(tms);

    /* UART0 (console) */
    dev = qdev_new(TYPE_PL011);
    qdev_prop_set_chr(dev, "chardev", serial_hd(0));
    s = SYS_BUS_DEVICE(dev);
    sysbus_realize_and_unref(s, &error_fatal);
    memory_region_add_subregion(sysmem, TCC8031_UART0_BASE,
                                sysbus_mmio_get_region(s, 0));
    sysbus_connect_irq(s, 0,
                       qdev_get_gpio_in(tms->gic, TCC8031_UART0_IRQ));

    /* eMMC controller (sdhc0).  Uses the generic SDHCI host at the address
     * and IRQ the dtb assigns to the eMMC slot, with a 'emmc' card backed by
     * the system image attached via -sd system.img. */
    {
        DeviceState *sdhci = qdev_new(TYPE_SYSBUS_SDHCI);
        SysBusDevice *sdbusdev = SYS_BUS_DEVICE(sdhci);
        DriveInfo *dinfo = drive_get(IF_SD, 0, 0);
        DeviceState *card;

        sysbus_realize_and_unref(sdbusdev, &error_fatal);
        memory_region_add_subregion(sysmem, TCC8031_EMMC_BASE,
                                    sysbus_mmio_get_region(sdbusdev, 0));
        {
            qemu_irq gic_irq = qdev_get_gpio_in(tms->gic, TCC8031_EMMC_IRQ);
            const char *dus = getenv("TCC8031_EMMC_IRQ_DELAY_US");
            if (dus && atoi(dus) > 0) {
                sysbus_connect_irq(sdbusdev, 0,
                                   tcc8031_delayed_irq_new(gic_irq,
                                                           (int64_t)atoi(dus) * 1000));
            } else {
                sysbus_connect_irq(sdbusdev, 0, gic_irq);
            }
        }

        if (dinfo) {
            card = qdev_new(TYPE_EMMC);
            qdev_prop_set_drive_err(card, "drive", blk_by_legacy_dinfo(dinfo),
                                    &error_fatal);
            qdev_realize_and_unref(card,
                                   qdev_get_child_bus(sdhci, "sd-bus"),
                                   &error_fatal);
        }
    }

    /* Dummy PHY/clock block for the sdhci-tcc driver's version/channel probe.
     *
     * The dtb assigns the eMMC (sdhc0) a *fourth* reg segment at 0x164700fc
     * (4 bytes) which is the shared "system version" register.  We map a
     * wider PHY region (0x16470000-0x16471000) so reads of that register and
     * any deeper private offsets land in real RAM (return 0) instead of
     * 0xffffffff.
     */
    {
        MemoryRegion *phy = g_new(MemoryRegion, 1);
        memory_region_init_ram(phy, NULL, "tcc8031.sdhc-phy",
                               TCC8031_EMMC_PHY_SIZE, &error_fatal);
        memory_region_add_subregion(sysmem, TCC8031_EMMC_PHY_BASE, phy);
    }

    /* Dummy CKC clock block so clock/version reads return 0 instead of
     * 0xffffffff (tcc_init_timer already shows clk_rate=0xffffffff).  Map all
     * 13 dtb reg segments (not just the 0x14000000 main block) and log reads
     * so we can pinpoint the version/clock-frequency register. */
    for (unsigned i = 0; i < ARRAY_SIZE(tcc8031_ckc_segs); i++) {
        MemoryRegion *ckc = g_new(MemoryRegion, 1);
        memory_region_init_io(ckc, NULL, &tcc8031_ckc_ops,
                              (void *)(uintptr_t)tcc8031_ckc_segs[i].base,
                              "tcc8031.ckc", tcc8031_ckc_segs[i].size);
        memory_region_add_subregion(sysmem, tcc8031_ckc_segs[i].base, ckc);
    }

    /* dwc_otg (USB 2.0 OTG) minimal model: return a valid SNPSID so the
     * probe does not hit the "Bad value for SNPSID" -> remove -> workqueue
     * deadlock -> panic path. */
    {
        MemoryRegion *otg = g_new(MemoryRegion, 1);
        memory_region_init_io(otg, NULL, &tcc8031_dwc_otg_ops, NULL,
                              "tcc8031.dwc_otg", TCC8031_DWC_OTG_SIZE);
        memory_region_add_subregion(sysmem, TCC8031_DWC_OTG_BASE, otg);
    }

    /* I2C controllers: map all eight masters + shared PHY block so the
     * goodix-ts touchscreen probe sees "bus idle" and exits cleanly instead
     * of looping "IC working abnormally" and wedging init. */
    for (unsigned i = 0; i < TCC8031_I2C_NUM; i++) {
        MemoryRegion *i2c = g_new(MemoryRegion, 1);
        memory_region_init_io(i2c, NULL, &tcc8031_i2c_ops, NULL,
                              "tcc8031.i2c", TCC8031_I2C_SIZE);
        memory_region_add_subregion(sysmem, TCC8031_I2C_BASE + i * TCC8031_I2C_STRIDE,
                                    i2c);
    }
    {
        MemoryRegion *i2c_phy = g_new(MemoryRegion, 1);
        memory_region_init_io(i2c_phy, NULL, &tcc8031_i2c_ops, NULL,
                              "tcc8031.i2c-phy", TCC8031_I2C_PHY_SIZE);
        memory_region_add_subregion(sysmem, TCC8031_I2C_PHY_BASE, i2c_phy);
    }

    /* Pin controller / GPIO: map both reg segments so goodix-ts's reset-GPIO
     * loop sees idle registers instead of 0xffffffff and stops starving init. */
    {
        MemoryRegion *pinctrl = g_new(MemoryRegion, 1);
        memory_region_init_io(pinctrl, NULL, &tcc8031_pinctrl_ops, NULL,
                              "tcc8031.pinctrl", TCC8031_PINCTRL_SIZE);
        memory_region_add_subregion(sysmem, TCC8031_PINCTRL_BASE, pinctrl);

        MemoryRegion *pinctrl2 = g_new(MemoryRegion, 1);
        memory_region_init_io(pinctrl2, NULL, &tcc8031_pinctrl_ops, NULL,
                              "tcc8031.pinctrl2", TCC8031_PINCTRL_SIZE2);
        memory_region_add_subregion(sysmem, TCC8031_PINCTRL_BASE2, pinctrl2);
    }

    /* Mali GPU: minimal ID/feature + reset + job-done registers so the kbase
     * driver probes, /dev/mali appears, and submitted jobs complete (instead
     * of stalling on the "Job Hard-Stopped" watchdog).  The "GPU" IRQ line is
     * raised on reset completion and the "JOB" IRQ on job completion. */
    {
        MemoryRegion *mali = g_new(MemoryRegion, 1);
        memset(&tcc8031_mali_state, 0, sizeof(tcc8031_mali_state));
        tcc8031_mali_state.pending_mask = 0;
        memory_region_init_io(mali, NULL, &tcc8031_mali_ops, &tcc8031_mali_state,
                              "tcc8031.mali", TCC8031_MALI_SIZE);
        memory_region_add_subregion(sysmem, TCC8031_MALI_BASE, mali);

        /* Timers for deferred reset completion and job completion. */
        tcc8031_mali_state.reset_timer =
            timer_new_ns(QEMU_CLOCK_VIRTUAL, tcc8031_mali_reset_done_cb,
                         &tcc8031_mali_state);
        tcc8031_mali_state.job_timer =
            timer_new_ns(QEMU_CLOCK_VIRTUAL, tcc8031_mali_job_done_cb,
                         &tcc8031_mali_state);

        /* Wire the "JOB" IRQ (SPI 128) and "GPU" IRQ (SPI 130); MMU (SPI 129)
         * is tied off (level 0). */
        tcc8031_mali_state.irq_job =
            qdev_get_gpio_in(tms->gic, TCC8031_MALI_IRQ_JOB);
        tcc8031_mali_state.irq_gpu =
            qdev_get_gpio_in(tms->gic, TCC8031_MALI_IRQ_GPU);
        if (getenv("TCC8031_MALI_LOG")) {
            fprintf(stderr, "[mali] wired irq_job=%p (SPI %d) irq_gpu=%p (SPI %d)\n",
                    (void *)tcc8031_mali_state.irq_job, TCC8031_MALI_IRQ_JOB,
                    (void *)tcc8031_mali_state.irq_gpu, TCC8031_MALI_IRQ_GPU);
        }
    }

    /* VIOC display: disp0..2 register window + frame-done interrupt on the
     * shared VIOC SPI 119 so the fb driver's pan_display wait completes. */
    {
        MemoryRegion *vioc = g_new(MemoryRegion, 1);
        memset(&tcc8031_vioc_state, 0, sizeof(tcc8031_vioc_state));
        /* Legacy unassigned window read back 0xffffffff; keep that for every
         * register we do not specifically model. */
        for (unsigned i = 0; i < ARRAY_SIZE(tcc8031_vioc_state.regs); i++) {
            tcc8031_vioc_state.regs[i] = 0xffffffffU;
        }
        for (unsigned i = 0; i < ARRAY_SIZE(tcc8031_vioc_state.rdma_regs); i++) {
            tcc8031_vioc_state.rdma_regs[i] = 0xffffffffU;
        }
        memory_region_init_io(vioc, NULL, &tcc8031_vioc_ops,
                              &tcc8031_vioc_state, "tcc8031.vioc",
                              TCC8031_VIOC_MAP_SIZE);
        memory_region_add_subregion(sysmem, TCC8031_VIOC_DISP_BASE, vioc);
        tcc8031_vioc_state.frame_timer =
            timer_new_ns(QEMU_CLOCK_VIRTUAL, tcc8031_vioc_frame_done_cb,
                         &tcc8031_vioc_state);
        if (getenv("TCC8031_FB_DUMP") || getenv("TCC8031_FB_SHM")) {
            tcc8031_vioc_state.dump_timer =
                timer_new_ns(QEMU_CLOCK_VIRTUAL,
                             tcc8031_vioc_dump_periodic_cb,
                             &tcc8031_vioc_state);
            timer_mod(tcc8031_vioc_state.dump_timer,
                      qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) +
                      1000 * 1000000ULL);
        }
        tcc8031_vioc_state.irq_disp =
            qdev_get_gpio_in(tms->gic, TCC8031_VIOC_DISP_IRQ);
        if (getenv("TCC8031_VIOC_LOG")) {
            fprintf(stderr, "[vioc] mapped disp window @0x%llx size 0x%x, "
                    "irq=%p (SPI %d)\n",
                    (unsigned long long)TCC8031_VIOC_DISP_BASE,
                    TCC8031_VIOC_DISP_SIZE, (void *)tcc8031_vioc_state.irq_disp,
                    TCC8031_VIOC_DISP_IRQ);
        }
    }

    /* Boot info: load the kernel at the RAM base, no ATAGS board id */
    tms->bootinfo.loader_start = TCC8031_RAM_BASE;
    tms->bootinfo.board_id = -1;
    tms->bootinfo.ram_size = machine->ram_size;
    tms->bootinfo.psci_conduit = QEMU_PSCI_CONDUIT_SMC;

    if (!qtest_enabled()) {
        arm_load_kernel(ARM_CPU(qemu_get_cpu(0)), machine, &tms->bootinfo);
    }
}

static void tcc8031_machine_init(MachineClass *mc)
{
    mc->desc = "Telechips TCC8031 AVN SoC (TCC8030 EVB, main A53 core)";
    /*
     * The main kernel (4.14.65-tcc) is built as AArch32, so we default to the
     * ARMv8-in-AArch32 'max' CPU which supports the required LPAE + timer
     * features.  Override with -cpu cortex-a53 for a 64-bit kernel.
     */
    mc->default_cpu_type = ARM_CPU_TYPE_NAME("max");
    mc->max_cpus = TCC8031_NUM_CPUS;
    mc->default_ram_size = 2 * GiB;
    mc->init = tcc8031_init;
    mc->block_default_type = IF_NONE;
    mc->units_per_default_bus = 1;
    mc->ignore_memory_transaction_failures = true;
    mc->default_ram_id = "tcc8031.ram";
    mc->no_parallel = 1;
    mc->no_floppy = 1;
}

/* Use the EXTENDED form so .instance_size == sizeof(TCC8031MachineState).
 * DEFINE_MACHINE() hardcodes sizeof(MachineState); tcc8031_init() stores the
 * GIC pointer and arm_boot_info in the larger subclass, so the plain macro
 * caused an out-of-bounds heap write that corrupted neighbouring QOM objects
 * (random ~40% host crashes in object_get_container / canonical_path). */
DEFINE_MACHINE_EXTENDED("tcc8031", MACHINE, TCC8031MachineState,
                        tcc8031_machine_init, false, false, NULL)
