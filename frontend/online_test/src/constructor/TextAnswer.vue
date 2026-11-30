<script setup lang="ts">

import { computed, watch } from 'vue';

import { Question, TextAnswers } from './schemas';
const props = defineProps<{
    question: Question;
    answers: TextAnswers[];
}>();

// Вопрос с 0 баллов не оценивается: эталонного ответа у него нет.
const unscored = computed(() => (props.question.points ?? 1) === 0);

// Зачётному текстовому вопросу нужен эталон для сравнения — создаём пустой.
if (!unscored.value && props.answers.length === 0) {
    props.answers.push({ id: 1, questionId: props.question.questionId, text: "" });
}
// Если методист вернул баллы вопросу, который был без оценки, эталон снова нужен.
watch(() => props.question.points, (p) => {
    if ((p ?? 1) !== 0 && props.answers.length === 0) {
        props.answers.push({ id: 1, questionId: props.question.questionId, text: "" });
    }
});
</script>
<style lang="css" src="./style.css" />
<template>
    <div class="question">
        <div class="question-text-container">
            <label for="question-text"> Введите текст вопроса:</label>
            <textarea id="question-text" name="question-text" rows="3" class="question-textarea" v-model="props.question.text"></textarea>
        </div>
        <div class="text-ans-container" v-if="!unscored">
            <label for="answer"> Правильный ответ</label>
            <input type="text" name="answer" v-model="props.answers[0].text" />
        </div>
    </div>
</template>

