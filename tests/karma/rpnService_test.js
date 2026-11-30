'use strict';
beforeEach(module('SirepoApp'));

describe('rpnService', function() {

    it('should format numeric values as strings', inject(function(rpnService) {
        expect(rpnService.valueAsString(undefined)).toBeUndefined();
        expect(rpnService.valueAsString(0)).toBe('0');
        expect(rpnService.valueAsString(1.5)).toBe('1.5');
        expect(rpnService.valueAsString(10**8)).toBe('100000000');
        expect(rpnService.valueAsString(2e8)).toBe('2e+8');
    }));

    it('should return null for an unevaluated value', inject(function(rpnService) {
        expect(rpnService.valueAsString(null)).toBeNull();
    }));

    it('should not convert large numeric strings to exponential', inject(function(rpnService) {
        expect(rpnService.valueAsString('200000000')).toBe('200000000');
        expect(rpnService.valueAsString('1.5')).toBe('1.5');
        expect(rpnService.valueAsString('2 * x')).toBe('2 * x');
    }));
});
