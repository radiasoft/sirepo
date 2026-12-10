
import { pubSub } from '@/services/pubsub.js';
import { requestSender } from '@/services/requestsender.js';

export const DB_UPDATED = 'DbUpdated';

class DB {
    async batchCancel() {
        return await this.#sendBatch('cancel');
    }

    async batchListMaterials() {
        return (await this.#sendBatch('list_materials')).rows;
    }

    async batchRun(material_ids, reports) {
        return await this.#sendBatch('run', {material_ids, reports});
    }

    async batchStatus() {
        return await this.#sendBatch('status');
    }

    async calculateCost(material_id, is_public, processes, cmp, production_qty) {
        // goes through cortexSim (not cortexDb): the heavy computation runs
        // via an async statelessCompute call in template.cortex rather than
        // sirepo's single-threaded cortexDb action loop
        return await requestSender.sendRequest("cortexSim", {
            op_name: 'calculate_cost',
            op_args: {material_id, is_public, processes, cmp, production_qty},
        });
    }

    async deleteMaterial(material_id) {
        return await this.#send('delete_material', {material_id});
    }

    async featuredMaterials() {
        return (await this.#send('featured_materials')).op_result;
    }

    async impurityComparison(material_id, is_public, model) {
        // goes through cortexSim, which draws the plots on an agent
        return await requestSender.sendRequest("cortexSim", {
            op_name: 'impurity_comparison',
            op_args: {material_id, is_public, model},
        });
    }

    async impurityImage(material_id, is_public, model, name) {
        const r = await requestSender.sendRequest("cortexSim", {
            op_name: 'impurity_image',
            op_args: {material_id, is_public, model, name},
        });
        return r.image ? new Blob([new Uint8Array(r.image)], {type: 'image/png'}) : null;
    }

    async insertMaterial(file) {
        return await this.#send('insert_material', {}, file);
    }

    async listMaterials(model) {
        const r = await this.#send('list_materials', {model});
        if (r.op_result) {
            return r.op_result.rows;
        }
        //TODO(robnagler) should no op_result be logged?
        return [];
    }

    async loadCostInput(material_id, is_public) {
        const r = await this.#send('load_cost_input', {material_id, is_public});
        return r.op_result ? r.op_result.input : null;
    }

    async loadOutputZip(material_id, is_public, modelName) {
        const r = await this.#send('load_output_zip', {material_id, is_public, modelName});
        if (r.op_result && r.op_result.zipfile) {
            return new Blob([new Uint8Array(r.op_result.zipfile)], {type: 'application/zip'});
        }
        return null;
    }

    async loadSummary(material_id, is_public) {
        return (await this.#send('load_summary', {material_id, is_public})).op_result;
    }

    async materialDetail(material_id, is_public) {
        const r = await this.#send('material_detail', {material_id, is_public});
        if (r.error) {
            return r;
        }
        return r.op_result;
    }

    async pathwayAnalysis(material_id, is_public, model, metric, by_element, cooling_seconds) {
        // goes through cortexSim, which runs it on an agent, like calculateCost
        return await requestSender.sendRequest("cortexSim", {
            op_name: 'pathway_analysis',
            op_args: {material_id, is_public, model, metric, by_element, cooling_seconds},
        });
    }

    async pathwayNuclide(material_id, is_public, model, nuclide, cooling_seconds) {
        return await requestSender.sendRequest("cortexSim", {
            op_name: 'pathway_nuclide',
            op_args: {material_id, is_public, model, nuclide, cooling_seconds},
        });
    }

    async publicMaterials() {
        return (await this.#send('public_materials')).op_result;
    }

    async setMaterialPublic(material_id, is_public) {
        return await this.#send('set_material_public', {material_id, is_public});
    }

    async statImage(material_id, is_public, modelName, stat) {
        const r = await this.#send('stat_image', {material_id, is_public, modelName, stat});
        if (r.op_result && r.op_result.image) {
            return new Blob([new Uint8Array(r.op_result.image)], {type: 'image/png'});
        }
        return null;
    }

    updated() {
        pubSub.publish(DB_UPDATED);
    }

    async #send(op_name, op_args = {}, file = undefined) {
        const d = {op_name, op_args};
        if (file) {
            d.reqDataFile = file;
        }
        return await requestSender.sendRequest("cortexDb", d);

    }

    async #sendBatch(op_name, op_args = {}) {
        return await requestSender.sendRequest("cortexBatch", {op_name, op_args});
    }
}

export const db = new DB();
