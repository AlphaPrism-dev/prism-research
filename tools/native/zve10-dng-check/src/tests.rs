use super::*;

#[test]
fn every_pair_of_12_bit_codes() {
    // Independent encoder: concatenate the codes into one big-endian integer.
    for a in 0..=4095u32 {
        for b in 0..=4095u32 {
            let bytes = ((a << 12) | b).to_be_bytes();
            assert_eq!(packed12(&bytes[1..], 0), a as u16);
            assert_eq!(packed12(&bytes[1..], 1), b as u16);
        }
    }
}

#[test]
fn only_lossless_source_words_pass() {
    for shift in [0, 2] {
        let mut stats = Samples::new();
        let mut accepted = 0;
        for word in 0..=u16::MAX {
            let after_packing = (word >> shift) & 4095;
            let good = stats.row(&word.to_le_bytes(), shift, &[]).is_ok();
            assert_eq!(good, after_packing << shift == word);
            accepted += usize::from(good);
        }
        assert_eq!(accepted, 4096);
        assert!(stats.seen.iter().all(|&s| s));
    }
}

#[test]
fn a_full_mask_can_mean_only_two_codes() {
    let mut stats = Samples::new();
    stats.row(&[0, 0, 0xfc, 0x3f], 2, &[0, 15, 255]).unwrap();
    assert_eq!(stats.mask, 4095);
    assert_eq!(stats.seen.iter().filter(|&&s| s).count(), 2);
}

#[test]
fn sidecar_rejects_ambiguous_or_impossible_boundaries() {
    let text = r#"{"width":3840,"height":2160,"shift":2,"fps":23.976023976023978,
        "bayer":"RGGB","frames":1,"dropped":0,"bit_depth":12,"container_bits":16,
        "black_level":512}"#;
    let clip = Clip::parse(text).unwrap();
    clip.check_length(16_588_800).unwrap();
    for size in [0, 2_314_368, 16_588_799, 16_588_801, 33_177_600] {
        assert!(clip.check_length(size).is_err());
    }
    for (from, to) in [
        ("3840", "0"),
        ("3840", "3839"),
        ("3840", "3842"),
        ("2160", "2161"),
        ("3840", "18446744073709551616"),
        ("2160", "02160"),
        ("3840", "\"3840\""),
        ("RGGB", "GBRG"),
        ("512", "128"),
        ("23.976023976023978", "23.976"),
        ("\"shift\":2", "\"shift\":2,\"shift\":0"),
        ("\"frames\":1", "\"frames\":0"),
        ("\"bit_depth\":12", "\"bit_depth\":14"),
        ("\"container_bits\":16", "\"container_bits\":12"),
        ("\"dropped\":0,", ""),
        ("}", ",\"other\":1}"),
        ("}", ",}"),
        ("}", "} {}"),
    ] {
        assert!(
            Clip::parse(&text.replace(from, to)).is_err(),
            "{from} -> {to}"
        );
    }
}
